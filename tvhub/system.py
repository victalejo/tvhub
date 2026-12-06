"""Procesos del sistema: el Chromium de la TV y el volumen."""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import NamedTuple

import aiohttp

from .config import CDP_PORT, CHROMIUM_PROFILE, HUB_PORT

log = logging.getLogger(__name__)

VOLUME_ARGS = {
    "up": ("set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"),
    "down": ("set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"),
    "mute": ("set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"),
}


def desktop_env() -> dict[str, str]:
    uid = os.getuid()
    return {
        **os.environ,
        "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{uid}"),
        "WAYLAND_DISPLAY": os.environ.get("WAYLAND_DISPLAY", "wayland-0"),
    }


_VERSION_RE = re.compile(r"^(?:\d+:)?(\d+)\.")


def chromium_major(dpkg_version: str) -> str | None:
    """Versión mayor desde `dpkg-query` ("1:149.0.7827.114-1..." -> "149")."""
    m = _VERSION_RE.match(dpkg_version.strip())
    return m.group(1) if m else None


@functools.cache
def linux_user_agent(arch: str = "aarch64") -> str:
    """User-agent de Linux ARM coherente con el Widevine de Linux que baja Chromium.

    La Chromium de Raspberry Pi se presenta como ChromeOS; con el CDM de Linux,
    Netflix rechaza esa mezcla con el error E100. La versión se lee de dpkg (al
    instante) y no ejecutando Chromium, que al arrancar la Pi tarda más de 10 s.
    """
    major = None
    try:
        out = subprocess.run(
            ["dpkg-query", "-W", "-f=${Version}", "chromium"],
            capture_output=True, text=True, timeout=5, check=True).stdout
        major = chromium_major(out)
    except (OSError, subprocess.SubprocessError):
        pass
    if major is None:
        log.warning("no se pudo leer la versión de Chromium; uso 149")
        major = "149"
    return (f"Mozilla/5.0 (X11; Linux {arch}) AppleWebKit/537.36 "
            f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36")


def chromium_args() -> list[str]:
    return [
        "/usr/bin/chromium",
        f"--user-data-dir={CHROMIUM_PROFILE}",
        f"--remote-debugging-port={CDP_PORT}",
        "--remote-debugging-address=127.0.0.1",
        "--ozone-platform=wayland",
        f"--user-agent={linux_user_agent()}",
        "--kiosk",  # pantalla completa sin el aviso "mantén Esc para salir"
        "--lang=es-419",
        f"--app=http://127.0.0.1:{HUB_PORT}/tv",
        "--no-first-run",
        "--noerrdialogs",
        "--disable-session-crashed-bubble",
        # WebRtcPipeWireCamera: Chromium pide la cámara al portal del escritorio, que
        # muestra "Allow app to Use the Camera?" sobre la TV. La TV no tiene cámara.
        "--disable-features=Translate,TranslateUI,WebRtcPipeWireCamera",
        "--deny-permission-prompts",  # nada de "¿permitir notificaciones/ubicación?"
        "--disable-notifications",
        "--autoplay-policy=no-user-gesture-required",
        "--password-store=basic",
        "--hide-scrollbars",  # en una TV las barras de scroll solo estorban
    ]


def spawn_detached(args: list[str]) -> None:
    """Lanza un programa que debe sobrevivir al hub.

    No se usa asyncio.create_subprocess_exec: al cerrarse el event loop, asyncio mata
    a sus hijos. systemd-run --scope además lo saca del cgroup del servicio.
    """
    if shutil.which("systemd-run"):
        args = ["systemd-run", "--user", "--scope", "--quiet", "--collect", *args]
    subprocess.Popen(
        args, env=desktop_env(), stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


async def cdp_alive() -> bool:
    try:
        timeout = aiohttp.ClientTimeout(total=2)
        async with (aiohttp.ClientSession(timeout=timeout) as s,
                    s.get(f"http://127.0.0.1:{CDP_PORT}/json/version") as r):
            return r.status == 200
    except (TimeoutError, aiohttp.ClientError):
        return False


def wayland_ready(runtime_dir: Path, display: str) -> bool:
    """El escritorio está listo cuando existe su socket Wayland."""
    return (runtime_dir / display).exists()


def chromium_running() -> bool:
    """¿Hay un Chromium de la TV vivo (aunque todavía no responda por CDP)?"""
    r = subprocess.run(["pgrep", "-f", f"user-data-dir={CHROMIUM_PROFILE}"],
                       capture_output=True, check=False)
    return r.returncode == 0


async def _wait_for_desktop(stop: asyncio.Event) -> None:
    env = desktop_env()
    runtime, display = Path(env["XDG_RUNTIME_DIR"]), env["WAYLAND_DISPLAY"]
    while not stop.is_set() and not wayland_ready(runtime, display):
        log.info("esperando al escritorio (%s)", runtime / display)
        try:
            await asyncio.wait_for(stop.wait(), timeout=2)
        except TimeoutError:
            pass


async def keep_chromium(stop: asyncio.Event) -> None:
    """Abre el Chromium de la TV cuando el escritorio esté listo y lo reabre si se cierra."""
    CHROMIUM_PROFILE.mkdir(parents=True, exist_ok=True)
    await _wait_for_desktop(stop)
    while not stop.is_set():
        if not await cdp_alive():
            if chromium_running():
                log.warning("Chromium de la TV vivo pero sin responder; espero")
            else:
                await _launch_chromium()
        try:
            await asyncio.wait_for(stop.wait(), timeout=10)
        except TimeoutError:
            pass


BLOCK = 2  # valor de Chromium para "bloquear" un permiso
PROFILE_PREFS = {
    "translate": {"enabled": False},
    "profile": {"default_content_setting_values": {
        "notifications": BLOCK, "geolocation": BLOCK,
        "media_stream_camera": BLOCK, "media_stream_mic": BLOCK,
    }},
    "credentials_enable_service": False,  # sin "¿guardar contraseña?"
}


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in extra.items():
        out[k] = _merge(out.get(k, {}), v) if isinstance(v, dict) else v
    return out


def prepare_profile(profile: Path = CHROMIUM_PROFILE) -> None:
    """Aplica PROFILE_PREFS al perfil de la TV (con Chromium cerrado, si no lo pisa)."""
    prefs_path = profile / "Default" / "Preferences"
    prefs_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        current = json.loads(prefs_path.read_text()) if prefs_path.exists() else {}
    except (OSError, json.JSONDecodeError):
        log.warning("Preferences ilegible; se recrea")
        current = {}
    prefs_path.write_text(json.dumps(_merge(current, PROFILE_PREFS)))


async def _launch_chromium() -> None:
    """Abre Chromium y espera hasta 45 s a que responda, para no abrir dos ventanas."""
    log.info("abriendo Chromium de la TV")
    prepare_profile()
    try:
        spawn_detached(chromium_args())
    except OSError:
        log.exception("no se pudo abrir Chromium")
        await asyncio.sleep(30)
        return
    for _ in range(45):
        await asyncio.sleep(1)
        if await cdp_alive():
            return
    log.error("Chromium no respondió en 45 s")


class Volume(NamedTuple):
    percent: int
    muted: bool


_VOLUME_RE = re.compile(r"Volume:\s*([0-9.]+)(\s*\[MUTED\])?")


def parse_volume(out: str) -> Volume | None:
    """Interpreta `wpctl get-volume` ("Volume: 0.40 [MUTED]")."""
    m = _VOLUME_RE.search(out)
    if not m:
        return None
    try:
        return Volume(round(float(m.group(1)) * 100), m.group(2) is not None)
    except ValueError:
        return None


async def set_volume(direction: str) -> Volume | None:
    """Sube/baja/silencia y devuelve el volumen resultante (None si no se pudo leer)."""
    proc = await asyncio.create_subprocess_exec(
        "wpctl", *VOLUME_ARGS[direction], env=desktop_env())
    if await proc.wait() != 0:
        log.warning("wpctl falló (%s)", direction)
    proc = await asyncio.create_subprocess_exec(
        "wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@", env=desktop_env(),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    out, _ = await proc.communicate()
    return parse_volume(out.decode(errors="replace"))
