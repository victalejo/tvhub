"""Puntero del trackpad: junta movimientos para que la TV no se quede atrás del dedo."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Protocol

log = logging.getLogger(__name__)

VIEWPORT_TTL = 5.0  # segundos que se reutiliza el tamaño de la pantalla


class Tab(Protocol):
    async def send(self, method: str, params: dict | None = None) -> dict: ...
    async def evaluate(self, expression: str): ...


class Pointer:
    def __init__(self, tab: Tab) -> None:
        self._tab = tab
        self._pos = (960.0, 540.0)
        self._pending = (0, 0)
        self._viewport: tuple[float, float] | None = None
        self._viewport_at = 0.0
        self._lock = asyncio.Lock()
        self._worker: asyncio.Task | None = None

    @property
    def position(self) -> tuple[float, float]:
        return self._pos

    def queue_move(self, dx: int, dy: int) -> None:
        """No espera: suma el movimiento y deja que un solo worker lo aplique."""
        self._pending = (self._pending[0] + dx, self._pending[1] + dy)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._drain())

    async def flush(self) -> None:
        if self._worker is not None:
            await self._worker
        async with self._lock:
            await self._apply_pending()

    async def click(self) -> None:
        async with self._lock:
            await self._apply_pending()
            x, y = self._pos
            for kind in ("mousePressed", "mouseReleased"):
                await self._tab.send("Input.dispatchMouseEvent", {
                    "type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})

    async def scroll(self, dy: int) -> None:
        x, y = self._pos
        await self._tab.send("Input.dispatchMouseEvent", {
            "type": "mouseWheel", "x": x, "y": y, "deltaX": 0, "deltaY": dy})

    def invalidate_viewport(self) -> None:
        self._viewport = None

    async def _drain(self) -> None:
        try:
            while self._pending != (0, 0):
                async with self._lock:
                    await self._apply_pending()
        except Exception:
            log.exception("no se pudo mover el puntero")
            self._pending = (0, 0)

    async def _apply_pending(self) -> None:
        dx, dy = self._pending
        if (dx, dy) == (0, 0):
            return
        self._pending = (0, 0)
        w, h = await self._viewport_size()
        x = min(max(self._pos[0] + dx, 0), w - 1)
        y = min(max(self._pos[1] + dy, 0), h - 1)
        self._pos = (x, y)
        await asyncio.gather(
            self._tab.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y}),
            self._tab.evaluate(f"window.__tvc && window.__tvc({x},{y})"),
        )

    async def _viewport_size(self) -> tuple[float, float]:
        now = time.monotonic()
        if self._viewport is None or now - self._viewport_at > VIEWPORT_TTL:
            m = await self._tab.send("Page.getLayoutMetrics")
            vp = m.get("cssVisualViewport") or m.get("layoutViewport") or {}
            self._viewport = (float(vp.get("clientWidth", 1920)),
                              float(vp.get("clientHeight", 1080)))
            self._viewport_at = now
        return self._viewport
