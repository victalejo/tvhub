"""Vigilante: si la TV queda en blanco o en una página de error, vuelve al inicio.

Pasó tras reiniciar la Pi: Chromium abrió /tv antes de que el sistema estuviera listo
y la página quedó vacía, sin que nada la recargara.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Protocol

log = logging.getLogger(__name__)

INTERVAL = 20  # segundos entre revisiones
_BROKEN_PREFIXES = ("about:blank", "chrome-error://", "data:")

# Lee todo lo necesario en una sola llamada a la página.
_PROBE_JS = (
    "JSON.stringify({url: location.href, title: document.title,"
    " tiles: document.querySelectorAll('.tile').length})"
)


class Tab(Protocol):
    async def evaluate(self, expression: str): ...
    async def navigate(self, url: str, user_agent: str | None) -> None: ...


def needs_recovery(url: str, title: str, tiles: int, home: str) -> bool:
    """¿La TV quedó rota? Solo mira el inicio y las páginas vacías/de error, nunca las apps."""
    if url.startswith(_BROKEN_PREFIXES):
        return True
    if url.startswith(home):
        return title != "TV Hub" or tiles == 0
    return False


async def check_once(tab: Tab, home: str) -> bool:
    """Revisa la TV y la recupera si hace falta. Devuelve True si tuvo que recuperarla."""
    raw = await tab.evaluate(_PROBE_JS)
    try:
        state = json.loads(raw or "{}")
    except (TypeError, ValueError):
        state = {}
    url = str(state.get("url", ""))
    if not needs_recovery(url, str(state.get("title", "")), int(state.get("tiles", 0)), home):
        return False
    log.warning("la TV quedó en blanco o con error (%s); vuelvo al inicio", url or "sin URL")
    await tab.navigate(home, None)
    return True


async def run(tab: Tab, home: str, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=INTERVAL)
            return
        except TimeoutError:
            pass
        try:
            await check_once(tab, home)
        except Exception:
            log.debug("vigilante: la TV no respondió", exc_info=True)
