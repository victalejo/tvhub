"""Enviar a la TV: convierte un enlace pegado o compartido en la URL que abre la TV."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from .config import APPS_BY_ID, app_for_url

MAX_URL = 2000
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_PLAYLIST_ID = re.compile(r"^[A-Za-z0-9_-]{10,64}$")


def _extract_url(raw: str) -> str:
    """La hoja de compartir suele mandar "título https://…": toma el primer enlace."""
    raw = raw.strip()
    m = _URL_RE.search(raw)
    if m:
        return m.group(0)
    if raw and " " not in raw and "." in raw:  # "youtu.be/abc" sin esquema
        return "https://" + raw
    raise ValueError("No encontré un enlace")


def _youtube_tv_url(parsed) -> str:
    host = (parsed.hostname or "").lower()
    query = parse_qs(parsed.query)
    parts = [p for p in parsed.path.split("/") if p]
    video = None
    if host == "youtu.be" or host.endswith(".youtu.be"):
        video = parts[0] if parts else None
    elif parts and parts[0] in ("shorts", "live", "embed", "v") and len(parts) > 1:
        video = parts[1]
    elif parts and parts[0] == "watch":
        video = (query.get("v") or [None])[0]
    if not video or not _VIDEO_ID.match(video):
        raise ValueError("Ese enlace de YouTube no es un video")
    url = f"https://www.youtube.com/tv#/watch?v={video}"
    playlist = (query.get("list") or [""])[0]
    if playlist and _PLAYLIST_ID.match(playlist):
        url += f"&list={playlist}"
    return url


def resolve_cast(raw: str) -> tuple[str, str]:
    """Devuelve (id de la app, URL a abrir). Lanza ValueError si no se puede."""
    if not isinstance(raw, str):
        raise ValueError("enlace inválido")
    url = _extract_url(raw[:MAX_URL])
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.username or parsed.password:
        raise ValueError("enlace inválido")
    app_id = app_for_url(url)
    if app_id is None:
        names = ", ".join(a.name for a in APPS_BY_ID.values())
        raise ValueError(f"Solo se pueden enviar enlaces de: {names}")
    if app_id == "youtube":
        return app_id, _youtube_tv_url(parsed)
    return app_id, parsed._replace(scheme="https").geturl()
