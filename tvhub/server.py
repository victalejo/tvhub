"""Servidor del TV Hub: pantalla de inicio para la TV y control remoto para el celular."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from pathlib import Path

from aiohttp import WSMsgType, web

from . import watchdog
from .cdp import TabClient
from .commands import parse_message
from .config import APPS, APPS_BY_ID, CDP_PORT, HUB_PORT, load_secrets
from .controller import HOME_URL, Controller
from .recent import clean_title
from .system import keep_chromium

log = logging.getLogger("tvhub")
WEB = Path(__file__).resolve().parent / "web"
COOKIE = "tvhub"
LOCAL = ("127.0.0.1", "::1")


def _session_value(token: str) -> str:
    """La cookie no es la llave de vinculación: se deriva de ella."""
    return hmac.new(token.encode(), b"tvhub-remote-session-v1", hashlib.sha256).hexdigest()


def _authorized(request: web.Request) -> bool:
    """Sesión por cookie o por ?s= (el ícono de inicio de iOS no comparte cookies con Safari)."""
    expected = _session_value(request.app["secrets"].token)
    for given in (request.cookies.get(COOKIE, ""), request.query.get("s", "")):
        if given and hmac.compare_digest(given, expected):
            return True
    return False


def _is_local(request: web.Request) -> bool:
    """Solo conexiones directas desde la propia Pi (nunca a través de un proxy)."""
    return request.remote in LOCAL and "X-Forwarded-For" not in request.headers


def _same_origin(request: web.Request) -> bool:
    origin = request.headers.get("Origin")
    if origin is None:
        return request.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")
    return origin in (f"http://{request.host}", f"https://{request.host}")


async def tv_page(request: web.Request) -> web.StreamResponse:
    if not _is_local(request):
        raise web.HTTPForbidden(text="solo para la TV")
    return web.FileResponse(WEB / "tv.html")


async def pair(request: web.Request) -> web.StreamResponse:
    token = request.app["secrets"].token
    if not hmac.compare_digest(request.match_info["token"], token):
        raise web.HTTPForbidden(text="enlace inválido")
    session = _session_value(token)
    # La sesión va en la URL para que "Agregar a inicio" la conserve.
    resp = web.HTTPFound(f"/remote?s={session}")
    resp.set_cookie(COOKIE, session, max_age=60 * 60 * 24 * 365,
                    httponly=True, samesite="Lax")
    raise resp


async def remote_page(request: web.Request) -> web.StreamResponse:
    if not _authorized(request):
        raise web.HTTPForbidden(text="Abre el enlace de vinculación primero")
    return web.FileResponse(WEB / "remote.html")


async def apps_api(request: web.Request) -> web.Response:
    if not _is_local(request) and not _authorized(request):
        raise web.HTTPForbidden()
    apps = [{"id": a.id, "name": a.name, "color": a.color} for a in APPS]
    return web.json_response({"apps": apps})


async def launch_api(request: web.Request) -> web.Response:
    """Lo usa la pantalla de inicio de la TV (solo localhost y desde su propia página)."""
    if not _is_local(request) or not _same_origin(request):
        raise web.HTTPForbidden()
    try:
        cmd = parse_message({"t": "app", "id": request.match_info["app"]})
    except ValueError:
        raise web.HTTPNotFound()
    asyncio.create_task(_safe(request.app["ctl"].handle(cmd)))
    return web.json_response({"ok": True})


async def recent_api(request: web.Request) -> web.Response:
    """Lo último visto en cada app, para el botón «Continuar»."""
    if not _is_local(request) and not _authorized(request):
        raise web.HTTPForbidden()
    items = []
    for e in request.app["ctl"].recent.items():
        app = APPS_BY_ID.get(e["id"])
        if app:
            items.append({"id": app.id, "name": app.name, "color": app.color, "title": clean_title(e["title"], app.name)})
    return web.json_response({"recent": items})


async def resume_api(request: web.Request) -> web.Response:
    """Lo usa la pantalla de inicio de la TV (solo localhost y desde su propia página)."""
    if not _is_local(request) or not _same_origin(request):
        raise web.HTTPForbidden()
    try:
        cmd = parse_message({"t": "resume", "id": request.match_info["app"]})
    except ValueError:
        raise web.HTTPNotFound()
    asyncio.create_task(_safe(request.app["ctl"].handle(cmd)))
    return web.json_response({"ok": True})


async def cast_api(request: web.Request) -> web.Response:
    """Enviar a la TV desde un atajo de iOS: POST con {"url": ...} (o campo de formulario)."""
    if not _authorized(request) or not _same_origin(request):
        raise web.HTTPForbidden()
    try:
        if request.content_type == "application/json":
            body = await request.json()
            raw = body.get("url") if isinstance(body, dict) else None
        else:
            raw = (await request.post()).get("url")
        cmd = parse_message({"t": "cast", "url": raw})
    except (ValueError, RecursionError) as e:
        return web.json_response({"ok": False, "error": str(e)}, status=400)
    try:
        await request.app["ctl"].handle(cmd)
    except Exception:
        log.exception("cast falló")
        return web.json_response({"ok": False, "error": "La TV no respondió"}, status=502)
    return web.json_response({"ok": True, "app": cmd.value[0]})


async def _safe(coro) -> None:
    try:
        await coro
    except Exception:
        log.exception("comando falló")


async def ws_handler(request: web.Request) -> web.StreamResponse:
    if not _authorized(request) or not _same_origin(request):
        raise web.HTTPForbidden()
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    ctl: Controller = request.app["ctl"]
    await ws.send_str(ctl.state())
    async for msg in ws:
        if msg.type != WSMsgType.TEXT:
            continue
        try:
            cmd = parse_message(json.loads(msg.data))
        except (ValueError, RecursionError) as e:
            await ws.send_str(json.dumps({"error": str(e)}))
            continue
        if cmd.kind == "move":  # sin respuesta: el celular no espera nada
            ctl.queue_move(*cmd.value)
            continue
        try:
            await ctl.handle(cmd)
        except Exception:
            log.exception("comando %s falló", cmd)
            await ws.send_str(json.dumps({"error": "La TV no respondió"}))
        await ws.send_str(ctl.state())
    return ws


async def _startup(app: web.Application) -> None:
    app["stop"] = asyncio.Event()
    app["chromium"] = asyncio.create_task(keep_chromium(app["stop"]))
    app["tracker"] = asyncio.create_task(app["ctl"].track(app["stop"]))
    app["watchdog"] = asyncio.create_task(watchdog.run(app["tab"], HOME_URL, app["stop"]))


async def _cleanup(app: web.Application) -> None:
    if "stop" in app:
        app["stop"].set()
    await app["tab"].close()


def build_app(start_chromium: bool = True) -> web.Application:
    secrets = load_secrets()
    tab = TabClient(CDP_PORT)
    app = web.Application()
    app["secrets"] = secrets
    app["tab"] = tab
    app["ctl"] = Controller(tab)
    app.add_routes([
        web.get("/tv", tv_page),
        web.get("/p/{token}", pair),
        web.get("/remote", remote_page),
        web.get("/api/apps", apps_api),
        web.post("/api/launch/{app}", launch_api),
        web.post("/api/cast", cast_api),
        web.get("/api/recent", recent_api),
        web.post("/api/resume/{app}", resume_api),
        web.get("/ws", ws_handler),
        web.static("/static", WEB / "static"),
    ])
    if start_chromium:
        app.on_startup.append(_startup)
    app.on_cleanup.append(_cleanup)
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    web.run_app(build_app(), host="0.0.0.0", port=HUB_PORT, print=None,
                access_log=None)  # el log de accesos guardaría la llave de /p/<token>


if __name__ == "__main__":
    main()
