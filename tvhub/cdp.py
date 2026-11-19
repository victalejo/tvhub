"""Cliente mínimo de Chrome DevTools Protocol para la pestaña de la TV."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from pathlib import Path
from typing import Any

import aiohttp

log = logging.getLogger(__name__)

_INJECT = Path(__file__).parent / "inject"
SPATIAL_JS = (_INJECT / "spatial.js").read_text()
OSD_JS = (_INJECT / "osd.js").read_text()

# Cursor visible: los eventos de mouse por CDP no dibujan el puntero del sistema.
CURSOR_JS = """
(() => {
  if (window.__tvc) return;
  let el, timer;
  window.__tvc = (x, y) => {
    if (!el || !el.isConnected) {
      el = document.createElement('div');
      el.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;' +
        'width:22px;height:22px;margin:-11px 0 0 -11px;border-radius:50%;' +
        'background:rgba(255,255,255,.85);box-shadow:0 0 0 3px rgba(0,0,0,.5);' +
        'transition:opacity .3s';
      (document.body || document.documentElement).appendChild(el);
    }
    el.style.left = x + 'px'; el.style.top = y + 'px'; el.style.opacity = '1';
    clearTimeout(timer); timer = setTimeout(() => { el.style.opacity = '0'; }, 2500);
  };
})();
"""


class CDPError(RuntimeError):
    """Error devuelto por Chromium (la conexión sigue sana)."""


class CDPConnectionError(CDPError):
    """La conexión con Chromium se cayó o no respondió."""


class TabClient:
    """Mantiene una sesión con la pestaña de la TV en el Chromium del hub."""

    def __init__(self, port: int) -> None:
        self._port = port
        self._session: aiohttp.ClientSession | None = None
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._ids = itertools.count(1)
        self._reader: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._ua_overridden = False

    def _connected(self) -> bool:
        return self._ws is not None and not self._ws.closed

    async def _teardown(self) -> None:
        if self._reader is not None:
            self._reader.cancel()
        if self._ws is not None and not self._ws.closed:
            await self._ws.close()
        self._ws, self._reader = None, None

    async def _ensure(self, force: bool = False) -> None:
        async with self._lock:
            if self._connected() and not force:
                return
            await self._teardown()
            try:
                await self._connect()
            except Exception:
                await self._teardown()
                raise

    async def _connect(self) -> None:
        if self._session is None:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5))
        base = f"http://127.0.0.1:{self._port}"
        try:
            async with self._session.get(f"{base}/json/list") as r:
                targets = await r.json()
        except (TimeoutError, aiohttp.ClientError) as e:
            raise CDPConnectionError(f"Chromium de la TV no responde: {e}") from e
        pages = [t for t in targets if t.get("type") == "page"
                 and not t.get("url", "").startswith("devtools://")]
        if not pages:
            raise CDPConnectionError("Chromium de la TV sin pestañas")
        self._ws = await self._session.ws_connect(
            pages[0]["webSocketDebuggerUrl"], max_msg_size=0)
        self._pending = {}  # cada conexión tiene sus propias respuestas pendientes
        self._reader = asyncio.create_task(self._read_loop(self._ws, self._pending))
        await self._raw("Page.enable")
        for script in (CURSOR_JS, SPATIAL_JS, OSD_JS):
            await self._raw("Page.addScriptToEvaluateOnNewDocument", {"source": script})
            await self._raw("Runtime.evaluate", {"expression": script})
        self._ua_overridden = False  # los overrides mueren con la sesión anterior

    @staticmethod
    async def _read_loop(ws: aiohttp.ClientWebSocketResponse,
                         pending: dict[int, asyncio.Future]) -> None:
        try:
            async for msg in ws:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    continue
                data = json.loads(msg.data)
                fut = pending.pop(data.get("id"), None)
                if fut and not fut.done():
                    if "error" in data:
                        fut.set_exception(CDPError(str(data["error"])))
                    else:
                        fut.set_result(data.get("result", {}))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("lectura CDP cortada")
        finally:
            for fut in pending.values():
                if not fut.done():
                    fut.set_exception(CDPConnectionError("conexión CDP cerrada"))
            pending.clear()

    async def _raw(self, method: str, params: dict | None = None) -> dict:
        if not self._connected():
            raise CDPConnectionError("sin conexión")
        msg_id = next(self._ids)
        pending = self._pending
        fut = asyncio.get_running_loop().create_future()
        pending[msg_id] = fut
        try:
            await self._ws.send_str(json.dumps({"id": msg_id, "method": method,
                                                "params": params or {}}))
            return await asyncio.wait_for(fut, timeout=5)
        except TimeoutError as e:
            raise CDPConnectionError(f"{method} sin respuesta") from e
        except (aiohttp.ClientError, ConnectionError) as e:
            raise CDPConnectionError(str(e)) from e
        finally:
            pending.pop(msg_id, None)

    async def send(self, method: str, params: dict | None = None) -> dict:
        """Envía un comando; si la conexión se cayó, reconecta y reintenta una vez."""
        await self._ensure()
        try:
            return await self._raw(method, params)
        except CDPConnectionError:
            await self._ensure(force=True)
            return await self._raw(method, params)

    async def evaluate(self, expression: str) -> Any:
        res = await self.send("Runtime.evaluate",
                              {"expression": expression, "returnByValue": True})
        return res.get("result", {}).get("value")

    async def press(self, key: str, code: str, vk: int) -> None:
        base = {"key": key, "code": code, "windowsVirtualKeyCode": vk,
                "nativeVirtualKeyCode": vk}
        down = {**base, "type": "keyDown"}
        if len(key) == 1:
            down = {**down, "text": key}
        await self.send("Input.dispatchKeyEvent", down)
        await self.send("Input.dispatchKeyEvent", {**base, "type": "keyUp"})

    async def navigate(self, url: str, user_agent: str | None) -> None:
        """Navega; el user-agent de TV solo vive mientras se usa.

        Network.setUserAgentOverride borra también navigator.userAgentData, y Netflix
        rechaza esa identidad incoherente (error E100). Para quitarlo se reabre la
        sesión CDP, lo que descarta todos sus overrides.
        """
        if user_agent:
            await self.send("Network.setUserAgentOverride", {"userAgent": user_agent})
            self._ua_overridden = True
        elif self._ua_overridden:
            await self._ensure(force=True)
        await self.send("Page.navigate", {"url": url})

    async def close(self) -> None:
        await self._teardown()
        if self._session:
            await self._session.close()
