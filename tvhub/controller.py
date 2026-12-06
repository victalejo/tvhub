"""Orquesta: recibe comandos validados y los manda al Chromium de la TV o al sistema."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from .cdp import TabClient
from .commands import KEY_DEFS, MAX_QUEUE, Command, browser_action
from .config import APPS_BY_ID, HUB_PORT, App, app_for_url
from .pointer import Pointer
from .system import Volume, linux_user_agent, set_volume

log = logging.getLogger(__name__)

HOME_URL = f"http://127.0.0.1:{HUB_PORT}/tv"

# Se evalúa con cada orden (redefine window.__tvmedia): así funciona
# también en páginas abiertas antes de que el hub arrancara.
MEDIA_JS = (Path(__file__).parent / "inject" / "media.js").read_text()
# Si la página está ocupada (p. ej. el reproductor de Netflix decodificando en la Pi),
# el celular no debe quedarse esperando.
MEDIA_TIMEOUT = 6.0

# Cola: cada cuántos segundos se revisa si el video actual terminó, y cuánto se espera
# tras abrir uno antes de volver a mirar (la página anterior aún puede estar cargada).
QUEUE_POLL = 2.0
QUEUE_GRACE = 8.0
# Termina = el <video> principal de YouTube (sin anuncio) a menos de 1 s del final.
QUEUE_PROBE = (
    "JSON.stringify((() => { const v = document.querySelector('video');"
    " const yt = location.hostname.endsWith('youtube.com');"
    " const watch = yt && location.hash.startsWith('#/watch');"
    " const ad = !!document.querySelector('.html5-video-player.ad-showing');"
    " return {watch, ended: !!(watch && v && !ad && v.duration > 0 &&"
    " (v.ended || v.duration - v.currentTime < 1))}; })())")


@dataclass
class QueueItem:
    app_id: str
    url: str
    title: str = ""


def app_user_agent(app: App) -> str | None:
    """User-agent que se fuerza al abrir la app (None: el del Chromium de la TV)."""
    if app.user_agent:
        return app.user_agent
    return linux_user_agent(app.spoof_arch) if app.spoof_arch else None


class MediaError(Exception):
    """Aviso para el celular: «No hay nada reproduciéndose», «Nada que saltar»…"""


class Controller:
    def __init__(self, tab: TabClient) -> None:
        self._tab = tab
        self._pointer = Pointer(tab)
        self._volume: Volume | None = None
        self._media: dict | None = None
        self._profile_task: asyncio.Task | None = None
        self._queue: list[QueueItem] = []
        self._queue_task: asyncio.Task | None = None
        self._queue_lock = asyncio.Lock()
        self._busy_until = 0.0
        self.on_change: Callable[[], None] | None = None

    def queue_move(self, dx: int, dy: int) -> None:
        """Camino rápido del trackpad: no espera a Chromium."""
        self._pointer.queue_move(dx, dy)

    async def handle(self, cmd: Command) -> bool | None:
        """Ejecuta un comando. Para «enqueue» devuelve si quedó en la cola."""
        if cmd.kind == "move":
            self.queue_move(*cmd.value)
        elif cmd.kind == "vol":
            await self._change_volume(cmd.value)
        elif cmd.kind == "app":
            await self.launch(cmd.value)
        elif cmd.kind == "cast":
            await self.cast(*cmd.value)
        elif cmd.kind == "enqueue":
            return await self.enqueue(*cmd.value)
        elif cmd.kind == "queue":
            await self._queue_action(*cmd.value)
        elif cmd.kind == "key":
            await self._key(cmd.value)
        elif cmd.kind == "text":
            await self._tab.send("Input.insertText", {"text": cmd.value})
        elif cmd.kind == "click":
            await self._pointer.click()
        elif cmd.kind == "scroll":
            await self._pointer.scroll(cmd.value)
        elif cmd.kind == "media":
            await self._media_action(*cmd.value)

    async def _media_action(self, action: str, seconds: int) -> None:
        try:
            raw = await asyncio.wait_for(self._tab.evaluate(
                f"{MEDIA_JS}\nwindow.__tvmedia({json.dumps(action)}, {int(seconds)})"),
                MEDIA_TIMEOUT)
        except TimeoutError:
            if action == "status":
                return
            raise MediaError("La TV está ocupada y no respondió; prueba de nuevo") from None
        try:
            res = json.loads(raw or "{}")
        except (TypeError, ValueError):
            res = {}
        self._media = res.get("state") if isinstance(res.get("state"), dict) else None
        if res.get("key") == "next":
            await self._tab.press(*KEY_DEFS["forward"])
        if res.get("error") and action != "status":
            raise MediaError(str(res["error"]))

    async def launch(self, app_id: str) -> None:
        app = APPS_BY_ID[app_id]
        self._pointer.invalidate_viewport()
        await self._tab.navigate(app.url, app_user_agent(app))

    async def cast(self, app_id: str, url: str) -> None:
        """Abre un enlace concreto (video, título) en la app que le corresponde."""
        self._busy_until = time.monotonic() + QUEUE_GRACE
        self._pointer.invalidate_viewport()
        await self._tab.navigate(url, app_user_agent(APPS_BY_ID[app_id]))
        if self._profile_task:
            self._profile_task.cancel()
        if app_id == "youtube":
            self._profile_task = asyncio.create_task(self._pick_youtube_profile())

    async def enqueue(self, app_id: str, url: str) -> bool:
        """Agrega a la cola; si la TV no está viendo YouTube, lo reproduce ya.

        Devuelve True si quedó en la cola y False si empezó a reproducirse.
        """
        async with self._queue_lock:
            if not self._queue and not await self._youtube_busy():
                await self.cast(app_id, url)
                return False
            if len(self._queue) >= MAX_QUEUE:
                raise MediaError("La cola está llena")
            item = QueueItem(app_id, url)
            self._queue.append(item)
            asyncio.create_task(self._load_title(item))
            self._ensure_watcher()
        self._changed()
        return True

    async def _youtube_busy(self) -> bool:
        if time.monotonic() < self._busy_until:
            return True
        try:
            st = json.loads(await asyncio.wait_for(self._tab.evaluate(QUEUE_PROBE), MEDIA_TIMEOUT)
                            or "{}")
        except (TimeoutError, TypeError, ValueError):
            return False
        return bool(st.get("watch"))

    async def _queue_action(self, action: str, index: int, to: int = 0) -> None:
        async with self._queue_lock:
            if action == "clear":
                self._queue.clear()
            elif action == "remove":
                if index < len(self._queue):
                    del self._queue[index]
            elif action == "move":
                if index < len(self._queue):
                    self._queue.insert(min(to, len(self._queue) - 1), self._queue.pop(index))
            elif action == "skip":
                if not self._queue:
                    raise MediaError("La cola está vacía")
                await self._play_next()
        self._changed()

    async def _play_next(self) -> None:
        item = self._queue.pop(0)
        await self.cast(item.app_id, item.url)

    def _ensure_watcher(self) -> None:
        if self._queue_task is None or self._queue_task.done():
            self._queue_task = asyncio.create_task(self._watch_queue())

    async def _watch_queue(self) -> None:
        """Mientras haya cola, pasa al siguiente cuando termina el video actual."""
        while self._queue:
            await asyncio.sleep(QUEUE_POLL)
            if time.monotonic() < self._busy_until:
                continue
            try:
                st = json.loads(await asyncio.wait_for(
                    self._tab.evaluate(QUEUE_PROBE), MEDIA_TIMEOUT) or "{}")
                if not st.get("ended"):
                    continue
                async with self._queue_lock:
                    if self._queue:
                        await self._play_next()
                self._changed()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.warning("no se pudo revisar la cola")

    async def _load_title(self, item: QueueItem) -> None:
        """Título del video para mostrarlo en el celular (opcional: sin él se ve el enlace)."""
        try:
            import aiohttp
            video = item.url.split("v=", 1)[1].split("&")[0]
            watch = quote(f"https://www.youtube.com/watch?v={video}", safe="")
            api = "https://www.youtube.com/oembed?format=json&url=" + watch
            async with (aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as s,
                        s.get(api) as r):
                item.title = str((await r.json()).get("title", ""))[:120]
        except Exception:  # noqa: BLE001
            return
        self._changed()

    def _changed(self) -> None:
        if self.on_change:
            self.on_change()

    async def _pick_youtube_profile(self, tries: int = 10, delay: float = 2.0) -> None:
        """YouTube pide «¿Quién está viendo?» y retiene el link hasta elegir perfil.

        Si tras cargar el link no estamos en el video, pulsa OK sobre el perfil enfocado
        (el último usado); YouTube aplica entonces el destino guardado.
        """
        try:
            for _ in range(tries):
                await asyncio.sleep(delay)
                state = await self._tab.evaluate(
                    "JSON.stringify({h: location.hash, ready: document.readyState,"
                    " playing: !!(document.querySelector('video') &&"
                    " document.querySelector('video').duration)})")
                st = json.loads(state or "{}")
                if st.get("playing"):
                    return
                if st.get("ready") == "complete" and not st.get("h", "").startswith("#/watch"):
                    await self._tab.press(*KEY_DEFS["ok"])
                    return
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.warning("no se pudo elegir el perfil de YouTube")

    async def go_home(self) -> None:
        self._pointer.invalidate_viewport()
        await self._tab.navigate(HOME_URL, None)

    async def _change_volume(self, direction: str) -> None:
        self._volume = await set_volume(direction)
        if self._volume is None:
            return
        try:  # el indicador es decorativo: si falla, el volumen igual cambió
            await self._tab.evaluate(
                f"window.__tvosd && window.__tvosd({self._volume.percent}, "
                f"{json.dumps(self._volume.muted)})")
        except Exception:  # noqa: BLE001
            log.warning("no se pudo mostrar el indicador de volumen")

    async def _key(self, key: str) -> None:
        url = await self._tab.evaluate("location.href") or ""
        act = browser_action(key, app_for_url(url))
        if act.kind == "home":
            await self.go_home()
        elif act.kind == "spatial":
            handled = await self._tab.evaluate(
                f"window.__tvnav ? window.__tvnav({json.dumps(act.payload)}) : false")
            if not handled:  # p. ej. en el reproductor: tecla nativa
                await self._tab.press(*KEY_DEFS[act.payload])
        elif act.kind == "history_back":
            if url.startswith(HOME_URL):
                return
            await self._tab.evaluate("history.back()")
        else:
            await self._tab.press(*act.payload)

    def state(self) -> str:
        vol = self._volume
        return json.dumps({
            "volume": None if vol is None else {"percent": vol.percent, "muted": vol.muted},
            "media": self._media,
            "queue": [{"title": q.title} for q in self._queue],
        })
