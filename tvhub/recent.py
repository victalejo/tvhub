"""Seguir viendo: recuerda la última página útil de cada app para retomarla desde el inicio."""

from __future__ import annotations

import json
import os
import re
import time
from urllib.parse import urlparse

from . import config
from .config import APPS_BY_ID, app_for_url

MAX_URL = 2000
MAX_TITLE = 120
_NETFLIX = re.compile(r"^(/[a-z]{2}(-[A-Za-z]{2})?)?/(watch|title)/\d+")
_NOT_CONTENT = ("login", "signin", "sign-in", "signup", "auth", "account", "profiles", "error")


def resumable(url: str) -> str | None:
    """Id de la app si la URL es algo que vale la pena retomar (video, título); si no, None.

    Excluye portadas, buscadores, inicios de sesión y selectores de perfil.
    """
    app_id = app_for_url(url)
    if app_id is None or len(url) > MAX_URL:
        return None
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return None
    if app_id == "youtube":
        return app_id if parsed.fragment.startswith("/watch") else None
    if app_id == "netflix":
        return app_id if _NETFLIX.match(parsed.path) else None
    path = parsed.path.rstrip("/")
    if not path or any(w in path.lower() for w in _NOT_CONTENT):
        return None
    return app_id


_SEPARATORS = re.compile(r"\s+[—–|-]\s+")


def clean_title(title: str, app_name: str) -> str:
    """Quita el nombre de la app y títulos genéricos: «Dark — Netflix» → «Dark»; «YouTube on TV» → «»."""
    generic = {app_name.lower(), f"{app_name.lower()} on tv"}
    parts = [p for p in _SEPARATORS.split(title.strip()) if p.lower() not in generic]
    return " — ".join(parts)[:MAX_TITLE]


class RecentStore:
    """Una entrada por app en ~/.config/tvhub/recent.json (historial: solo lectura del dueño)."""

    def _path(self):
        return config.CONFIG_DIR / "recent.json"

    def _read(self) -> dict:
        try:
            data = json.loads(self._path().read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def record(self, app_id: str, url: str, title: str = "") -> bool:
        """Guarda la URL si es retomable y cambió. Devuelve True si guardó algo."""
        if app_id not in APPS_BY_ID or resumable(url) != app_id:
            return False
        data = self._read()
        old = data.get(app_id) or {}
        title = (title or "")[:MAX_TITLE]
        same = old.get("url") == url
        if same and (not title or old.get("title") == title):
            return False
        keep = str(old.get("title", "")) if same else ""
        entry = {"url": url, "title": title or keep, "ts": int(time.time())}
        data[app_id] = entry
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        return True

    def get(self, app_id: str) -> str | None:
        """URL guardada y validada de nuevo (el archivo se puede editar a mano)."""
        entry = self._read().get(app_id)
        url = entry.get("url") if isinstance(entry, dict) else None
        if isinstance(url, str) and resumable(url) == app_id:
            return url
        return None

    def items(self) -> list[dict]:
        """Entradas válidas, la más reciente primero: [{id, title, ts}]."""
        out = []
        for app_id, entry in self._read().items():
            if isinstance(entry, dict) and self.get(app_id):
                ts = entry.get("ts")
                out.append({"id": app_id, "title": str(entry.get("title", ""))[:MAX_TITLE],
                            "ts": ts if isinstance(ts, int) else 0})
        return sorted(out, key=lambda e: e["ts"], reverse=True)
