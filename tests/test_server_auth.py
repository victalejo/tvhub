import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from tvhub import server


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setattr("tvhub.config.CONFIG_DIR", tmp_path)
    (tmp_path / "config.json").write_text(json.dumps({"token": "llave-secreta"}))
    app = server.build_app(start_chromium=False)
    c = TestClient(TestServer(app))
    await c.start_server()
    yield c
    await c.close()


async def test_remote_sin_vincular_es_403(client):
    r = await client.get("/remote")
    assert r.status == 403


async def test_vincular_con_llave_mala_es_403(client):
    r = await client.get("/p/otra", allow_redirects=False)
    assert r.status == 403


async def test_vincular_da_cookie_derivada_no_la_llave(client):
    r = await client.get("/p/llave-secreta", allow_redirects=False)
    assert r.status == 302
    cookie = r.cookies["tvhub"].value
    assert cookie and cookie != "llave-secreta"
    r2 = await client.get("/remote")
    assert r2.status == 200


async def test_vincular_redirige_con_sesion_en_url(client):
    r = await client.get("/p/llave-secreta", allow_redirects=False)
    location = r.headers["Location"]
    assert location.startswith("/remote?s=") and "llave-secreta" not in location


async def test_remote_con_sesion_en_url_sin_cookie(client):
    r = await client.get("/p/llave-secreta", allow_redirects=False)
    location = r.headers["Location"]
    client.session.cookie_jar.clear()
    assert (await client.get(location)).status == 200
    assert (await client.get("/remote?s=falsa")).status == 403


async def test_ws_rechaza_otro_origen(client):
    await client.get("/p/llave-secreta", allow_redirects=False)
    r = await client.get("/ws", headers={"Origin": "http://evil.example"})
    assert r.status == 403


async def test_tv_rechaza_peticion_via_proxy(client):
    r = await client.get("/tv", headers={"X-Forwarded-For": "8.8.8.8"})
    assert r.status == 403


async def test_launch_rechaza_otro_sitio(client):
    r = await client.post("/api/launch/youtube", headers={"Origin": "https://www.youtube.com"})
    assert r.status == 403


async def test_launch_app_desconocida_404(client):
    r = await client.post("/api/launch/nada",
                          headers={"Origin": f"http://{client.host}:{client.port}"})
    assert r.status == 404


async def test_apps_lista_las_cuatro_sin_kodi(client):
    r = await client.get("/api/apps")
    assert r.status == 200
    ids = [a["id"] for a in (await r.json())["apps"]]
    assert ids == ["youtube", "netflix", "hbo", "paramount"]
