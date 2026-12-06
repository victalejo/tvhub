"""Configuración del TV Hub: puertos, catálogo de apps y ajustes por app."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

HUB_PORT = 8095
CDP_PORT = 9333  # 9222 lo usa el Chromium personal del usuario
TV_OUTPUT = "HDMI-A-1"
CONFIG_DIR = Path(os.environ.get("TVHUB_CONFIG_DIR", Path.home() / ".config" / "tvhub"))
CHROMIUM_PROFILE = Path.home() / ".local" / "share" / "tvhub" / "chromium"

# YouTube solo sirve la interfaz de TV (youtube.com/tv) a navegadores de TV.
TV_USER_AGENT = (
    "Mozilla/5.0 (SMART-TV; Linux; Tizen 6.0) AppleWebKit/538.1 "
    "(KHTML, like Gecko) Version/6.0 TV Safari/538.1"
)


@dataclass(frozen=True)
class App:
    id: str
    name: str
    kind: str  # "web"
    url: str = ""
    hosts: tuple[str, ...] = ()
    user_agent: str | None = None
    # Sitios que bloquean ARM (403): se presentan como Linux de otra arquitectura.
    spoof_arch: str | None = None
    back: str = "history"  # "history" o nombre de tecla
    playpause: str = "MediaPlayPause"
    spatial_nav: bool = False  # flechas/OK con navegación tipo TV (páginas hechas para mouse)
    color: str = "#333"
    extra: dict = field(default_factory=dict)


APPS: tuple[App, ...] = (
    App(
        id="youtube",
        name="YouTube",
        kind="web",
        url="https://www.youtube.com/tv",
        hosts=("youtube.com", "youtu.be"),
        user_agent=TV_USER_AGENT,
        back="Escape",
        playpause="MediaPlayPause",
        color="#ff0033",
    ),
    App(
        id="netflix",
        name="Netflix",
        kind="web",
        url="https://www.netflix.com/browse",
        hosts=("netflix.com",),
        back="history",
        playpause=" ",
        spatial_nav=True,
        color="#e50914",
    ),
    App(
        id="hbo",
        name="HBO Max",
        kind="web",
        url="https://play.hbomax.com/",
        hosts=("hbomax.com",),
        back="history",
        playpause=" ",
        spatial_nav=True,
        color="#5b2bd6",
    ),
    App(
        id="paramount",
        name="Paramount+",
        kind="web",
        url="https://www.paramountplus.com/",
        hosts=("paramountplus.com",),
        spoof_arch="x86_64",  # con "aarch64" el inicio de sesión responde 403
        back="history",
        playpause=" ",
        spatial_nav=True,
        color="#0064ff",
    ),
)

APPS_BY_ID: dict[str, App] = {a.id: a for a in APPS}


def app_for_url(url: str) -> str | None:
    """Devuelve el id de la app web a la que pertenece la URL (por host exacto)."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return None
    for app in APPS:
        for h in app.hosts:
            if host == h or host.endswith("." + h):
                return app.id
    return None


@dataclass(frozen=True)
class Secrets:
    token: str


def load_secrets() -> Secrets:
    """Lee ~/.config/tvhub/config.json; genera el token del control si falta."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    path = CONFIG_DIR / "config.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    if not data.get("token"):
        data = {**data, "token": secrets.token_urlsafe(18)}
        path.write_text(json.dumps(data, indent=2))
        path.chmod(0o600)
    return Secrets(token=data["token"])
