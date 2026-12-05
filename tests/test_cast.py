import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from tvhub import server
from tvhub.cast import resolve_cast
from tvhub.commands import parse_message


@pytest.mark.parametrize("raw,expected", [
    ("https://youtu.be/dQw4w9WgXcQ?si=abc",
     ("youtube", "https://www.youtube.com/tv#/watch?v=dQw4w9WgXcQ")),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30s",
     ("youtube", "https://www.youtube.com/tv#/watch?v=dQw4w9WgXcQ")),
    ("https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabcdefghij",
     ("youtube", "https://www.youtube.com/tv#/watch?v=dQw4w9WgXcQ&list=PLabcdefghij")),
    ("https://www.youtube.com/shorts/dQw4w9WgXcQ",
     ("youtube", "https://www.youtube.com/tv#/watch?v=dQw4w9WgXcQ")),
    ("Mira esto https://youtu.be/dQw4w9WgXcQ genial",
     ("youtube", "https://www.youtube.com/tv#/watch?v=dQw4w9WgXcQ")),
    ("youtu.be/dQw4w9WgXcQ",
     ("youtube", "https://www.youtube.com/tv#/watch?v=dQw4w9WgXcQ")),
    ("https://www.netflix.com/title/80100172",
     ("netflix", "https://www.netflix.com/title/80100172")),
    ("http://www.netflix.com/watch/80100172?trackId=1",
     ("netflix", "https://www.netflix.com/watch/80100172?trackId=1")),
])
def test_resolve_ok(raw, expected):
    assert resolve_cast(raw) == expected


@pytest.mark.parametrize("raw", [
    "", "hola", "https://evil.example/x", "https://netflix.com.evil.example/title/1",
    "https://netflix.com@evil.example/", "https://evilnetflix.com/title/1",
    "javascript:alert(1)", "file:///etc/passwd",
    "https://www.youtube.com/", "https://www.youtube.com/watch?v=corto",
    "https://www.youtube.com/watch?v=<script>", None, 5,
])
def test_resolve_rechaza(raw):
    with pytest.raises(ValueError):
        resolve_cast(raw)


def test_parse_cast():
    cmd = parse_message({"t": "cast", "url": "https://youtu.be/dQw4w9WgXcQ"})
    assert cmd.kind == "cast" and cmd.value[0] == "youtube"


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setattr("tvhub.config.CONFIG_DIR", tmp_path)
    (tmp_path / "config.json").write_text(json.dumps({"token": "llave-secreta"}))
    app = server.build_app(start_chromium=False)
    calls = []

    async def fake_cast(app_id, url):
        calls.append((app_id, url))

    app["ctl"].cast = fake_cast
    c = TestClient(TestServer(app))
    await c.start_server()
    c.calls = calls
    yield c
    await c.close()


async def _session(client) -> str:
    r = await client.get("/p/llave-secreta", allow_redirects=False)
    client.session.cookie_jar.clear()
    return r.headers["Location"].split("s=")[1]


async def test_cast_sin_sesion_403(client):
    r = await client.post("/api/cast", json={"url": "https://youtu.be/dQw4w9WgXcQ"})
    assert r.status == 403 and not client.calls


async def test_cast_json_con_sesion(client):
    s = await _session(client)
    r = await client.post(f"/api/cast?s={s}", json={"url": "https://youtu.be/dQw4w9WgXcQ"})
    assert r.status == 200 and (await r.json())["app"] == "youtube"
    assert client.calls == [("youtube", "https://www.youtube.com/tv#/watch?v=dQw4w9WgXcQ")]


async def test_cast_formulario(client):
    s = await _session(client)
    r = await client.post(f"/api/cast?s={s}", data={"url": "https://www.netflix.com/title/1"})
    assert r.status == 200 and client.calls[0][0] == "netflix"


async def test_cast_enlace_malo_400(client):
    s = await _session(client)
    r = await client.post(f"/api/cast?s={s}", json={"url": "https://evil.example/"})
    assert r.status == 400 and not client.calls


async def test_cast_otro_origen_403(client):
    s = await _session(client)
    r = await client.post(f"/api/cast?s={s}", json={"url": "https://youtu.be/dQw4w9WgXcQ"},
                          headers={"Origin": "http://evil.example"})
    assert r.status == 403


class _Tab:
    def __init__(self, states):
        self.states, self.pressed = list(states), []

    async def evaluate(self, expr):
        return json.dumps(self.states.pop(0))

    async def press(self, *a):
        self.pressed.append(a)


def _ctl(states):
    from tvhub.controller import Controller
    c = Controller(_Tab(states))
    return c, c._tab


async def test_perfil_se_elige_si_el_link_no_llego_al_video():
    c, tab = _ctl([{"h": "#/watch?v=x", "ready": "loading", "playing": False},
                   {"h": "#/", "ready": "complete", "playing": False}])
    await c._pick_youtube_profile(delay=0)
    assert len(tab.pressed) == 1


async def test_perfil_no_se_toca_si_ya_reproduce():
    c, tab = _ctl([{"h": "#/watch?v=x", "ready": "complete", "playing": True}])
    await c._pick_youtube_profile(delay=0)
    assert tab.pressed == []
