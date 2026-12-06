"""Validación de mensajes del control remoto y traducción a acciones."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .cast import resolve_cast
from .config import APPS_BY_ID

MAX_MOVE = 200
MAX_SCROLL = 2000
MAX_TEXT = 500
MAX_SEEK = 600  # ±10 min por salto relativo
MAX_POSITION = 24 * 3600  # posición absoluta: hasta 24 h

# Control de reproducción: acción -> si lleva segundos ("s")
MEDIA_ACTIONS = {"status": False, "playpause": False, "seek": True, "seekto": True,
                 "next": False, "subs": False, "skip": False}

# Cola de reproducción: acción -> si lleva índice ("i"; «move» también "to")
QUEUE_ACTIONS = {"skip": False, "clear": False, "remove": True, "move": True}
MAX_QUEUE = 50

NAV_KEYS = ("up", "down", "left", "right", "ok", "back", "home", "playpause",
            "rewind", "forward", "info", "menu", "backspace", "enter")

SPATIAL_KEYS = ("up", "down", "left", "right", "ok")

# (key, code, windowsVirtualKeyCode) para CDP Input.dispatchKeyEvent
KEY_DEFS: dict[str, tuple[str, str, int]] = {
    "up": ("ArrowUp", "ArrowUp", 38),
    "down": ("ArrowDown", "ArrowDown", 40),
    "left": ("ArrowLeft", "ArrowLeft", 37),
    "right": ("ArrowRight", "ArrowRight", 39),
    "ok": ("Enter", "Enter", 13),
    "enter": ("Enter", "Enter", 13),
    "backspace": ("Backspace", "Backspace", 8),
    "Escape": ("Escape", "Escape", 27),
    "MediaPlayPause": ("MediaPlayPause", "MediaPlayPause", 179),
    " ": (" ", "Space", 32),
    "rewind": ("MediaTrackPrevious", "MediaTrackPrevious", 177),
    "forward": ("MediaTrackNext", "MediaTrackNext", 176),
}


@dataclass(frozen=True)
class Command:
    kind: str  # key | app | cast | enqueue | queue | move | click | scroll | text | vol | media
    value: Any = None


@dataclass(frozen=True)
class BrowserAction:
    kind: str  # key | history_back | home | spatial
    payload: Any


def _num(raw: dict, name: str, limit: int) -> int:
    v = raw.get(name, 0)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{name} debe ser número")
    return int(max(-limit, min(limit, v)))


def parse_message(raw: Any) -> Command:
    """Valida un mensaje del celular. Lanza ValueError si no es válido."""
    if not isinstance(raw, dict):
        raise ValueError("mensaje debe ser objeto")
    t = raw.get("t")
    if t == "key":
        k = raw.get("k")
        if k not in NAV_KEYS:
            raise ValueError("tecla desconocida")
        return Command("key", k)
    if t == "app":
        app_id = raw.get("id")
        if app_id not in APPS_BY_ID:
            raise ValueError("app desconocida")
        return Command("app", app_id)
    if t == "cast":
        mode = raw.get("mode", "now")
        if mode not in ("now", "queue"):
            raise ValueError("modo inválido")
        target = resolve_cast(raw.get("url"))
        if mode == "now":
            return Command("cast", target)
        if target[0] != "youtube":
            raise ValueError("La cola solo funciona con enlaces de YouTube")
        return Command("enqueue", target)
    if t == "queue":
        a = raw.get("a")
        if a not in QUEUE_ACTIONS:
            raise ValueError("acción de cola desconocida")
        if not QUEUE_ACTIONS[a]:
            return Command("queue", (a, 0))
        i = raw.get("i")
        if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < MAX_QUEUE:
            raise ValueError("posición inválida")
        if a == "move":  # i = posición actual, to = posición nueva
            to = raw.get("to")
            if isinstance(to, bool) or not isinstance(to, int) or not 0 <= to < MAX_QUEUE:
                raise ValueError("posición inválida")
            return Command("queue", (a, i, to))
        return Command("queue", (a, i))
    if t == "move":
        return Command("move", (_num(raw, "dx", MAX_MOVE), _num(raw, "dy", MAX_MOVE)))
    if t == "scroll":
        return Command("scroll", _num(raw, "dy", MAX_SCROLL))
    if t == "click":
        return Command("click", None)
    if t == "text":
        s = raw.get("s")
        if not isinstance(s, str):
            raise ValueError("texto inválido")
        return Command("text", s[:MAX_TEXT])
    if t == "vol":
        d = raw.get("d")
        if d not in ("up", "down", "mute"):
            raise ValueError("volumen inválido")
        return Command("vol", d)
    if t == "media":
        a = raw.get("a")
        if a not in MEDIA_ACTIONS:
            raise ValueError("acción de reproducción desconocida")
        if not MEDIA_ACTIONS[a]:
            return Command("media", (a, 0))
        if a == "seekto":
            return Command("media", (a, max(0, _num(raw, "s", MAX_POSITION))))
        return Command("media", (a, _num(raw, "s", MAX_SEEK)))
    raise ValueError("tipo desconocido")


def browser_action(key: str, app_id: str | None) -> BrowserAction:
    """Qué hacer en el Chromium de la TV para una tecla, según la app activa."""
    if key == "home":
        return BrowserAction("home", None)
    app = APPS_BY_ID.get(app_id) if app_id else None
    if key == "back":
        if app is None or app.back == "history":
            return BrowserAction("history_back", None)
        return BrowserAction("key", KEY_DEFS[app.back])
    if key == "playpause":
        name = app.playpause if app else "MediaPlayPause"
        return BrowserAction("key", KEY_DEFS[name])
    if app is not None and app.spatial_nav and key in SPATIAL_KEYS:
        return BrowserAction("spatial", key)  # payload = dirección / "ok"
    if key in ("info", "menu"):
        return BrowserAction("key", KEY_DEFS["ok"])
    return BrowserAction("key", KEY_DEFS[key])

