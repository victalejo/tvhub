"""Orquesta: recibe comandos validados y los manda al Chromium de la TV o al sistema."""

from __future__ import annotations

import asyncio
import json
import logging

from .cdp import TabClient
from .commands import KEY_DEFS, Command, browser_action
from .config import APPS_BY_ID, HUB_PORT, app_for_url
from .pointer import Pointer
from .recent import RecentStore, resumable
from .system import Volume, set_volume

log = logging.getLogger(__name__)

HOME_URL = f"http://127.0.0.1:{HUB_PORT}/tv"


class Controller:
    def __init__(self, tab: TabClient, recent: RecentStore | None = None) -> None:
        self._tab = tab
        self.recent = recent or RecentStore()
        self._pointer = Pointer(tab)
        self._volume: Volume | None = None
        self._profile_task: asyncio.Task | None = None

    def queue_move(self, dx: int, dy: int) -> None:
        """Camino rápido del trackpad: no espera a Chromium."""
        self._pointer.queue_move(dx, dy)

    async def handle(self, cmd: Command) -> None:
        if cmd.kind == "move":
            self.queue_move(*cmd.value)
        elif cmd.kind == "vol":
            await self._change_volume(cmd.value)
        elif cmd.kind == "app":
            await self.launch(cmd.value)
        elif cmd.kind == "resume":
            await self.resume(cmd.value)
        elif cmd.kind == "cast":
            await self.cast(*cmd.value)
        elif cmd.kind == "key":
            await self._key(cmd.value)
        elif cmd.kind == "text":
            await self._tab.send("Input.insertText", {"text": cmd.value})
        elif cmd.kind == "click":
            await self._pointer.click()
        elif cmd.kind == "scroll":
            await self._pointer.scroll(cmd.value)

    async def remember(self) -> None:
        """Guarda lo que se está viendo (si vale la pena retomarlo) antes de salir o cambiar."""
        try:
            raw = await self._tab.evaluate(
                "JSON.stringify({u: location.href, t: document.title})")
            page = json.loads(raw or "{}")
            url = str(page.get("u", ""))
            app_id = resumable(url)
            if app_id:
                self.recent.record(app_id, url, str(page.get("t", "")))
        except Exception:
            log.debug("no se pudo recordar la página actual", exc_info=True)

    async def track(self, stop: asyncio.Event, interval: float = 30.0) -> None:
        """Va anotando lo que se ve, por si la TV se apaga o se reinicia sin pasar por el inicio."""
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
                return
            except TimeoutError:
                await self.remember()

    async def resume(self, app_id: str) -> None:
        """Retoma lo último visto en la app; si no hay nada guardado, abre la app normal."""
        url = self.recent.get(app_id)
        if url:
            await self.cast(app_id, url)
        else:
            await self.launch(app_id)

    async def launch(self, app_id: str) -> None:
        app = APPS_BY_ID[app_id]
        await self.remember()
        self._pointer.invalidate_viewport()
        await self._tab.navigate(app.url, app.user_agent)

    async def cast(self, app_id: str, url: str) -> None:
        """Abre un enlace concreto (video, título) en la app que le corresponde."""
        await self.remember()
        self.recent.record(app_id, url)
        self._pointer.invalidate_viewport()
        await self._tab.navigate(url, APPS_BY_ID[app_id].user_agent)
        if self._profile_task:
            self._profile_task.cancel()
        if app_id == "youtube":
            self._profile_task = asyncio.create_task(self._pick_youtube_profile())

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
        await self.remember()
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
        })
