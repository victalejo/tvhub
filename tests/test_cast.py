import asyncio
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


# ---- cola de reproducción ----

YT1 = "https://youtu.be/dQw4w9WgXcQ"
YT2 = "https://youtu.be/aaaaaaaaaaa"


def test_parse_encolar():
    cmd = parse_message({"t": "cast", "url": YT1, "mode": "queue"})
    assert cmd.kind == "enqueue" and cmd.value[0] == "youtube"
    assert parse_message({"t": "cast", "url": YT1, "mode": "now"}).kind == "cast"


@pytest.mark.parametrize("msg", [
    {"t": "cast", "url": "https://www.netflix.com/title/1", "mode": "queue"},
    {"t": "cast", "url": YT1, "mode": "otro"},
    {"t": "queue", "a": "explotar"},
    {"t": "queue", "a": "remove"},
    {"t": "queue", "a": "remove", "i": -1},
    {"t": "queue", "a": "remove", "i": True},
    {"t": "queue", "a": "move", "i": 0},
    {"t": "queue", "a": "move", "i": 0, "to": -1},
])
def test_parse_cola_rechaza(msg):
    with pytest.raises(ValueError):
        parse_message(msg)


class _QTab:
    """Pestaña falsa: responde al probe de la cola con el estado indicado."""

    def __init__(self, watch=False, ended=False):
        self.watch, self.ended, self.navigated = watch, ended, []

    async def evaluate(self, expr):
        return json.dumps({"watch": self.watch, "ended": self.ended})

    async def navigate(self, url, ua):
        self.navigated.append(url)

    async def press(self, *a):
        pass

    async def send(self, *a, **k):
        pass


def _qctl(**kw):
    from tvhub.controller import Controller
    c = Controller(_QTab(**kw))

    async def no_title(*args):
        pass

    c._load_title = no_title
    c._pick_youtube_profile = no_title
    return c, c._tab


def _yt(url):
    return resolve_cast(url)


async def test_encolar_sin_nada_reproduce_ya():
    c, tab = _qctl(watch=False)
    assert await c.enqueue(*_yt(YT1)) is False
    assert len(tab.navigated) == 1 and not c._queue


async def test_encolar_mientras_reproduce_queda_en_cola():
    c, tab = _qctl(watch=True)
    assert await c.enqueue(*_yt(YT1)) is True
    assert await c.enqueue(*_yt(YT2)) is True
    assert not tab.navigated and len(c._queue) == 2
    c._queue_task.cancel()


async def test_encolar_seguidos_no_pisa_el_primero():
    c, tab = _qctl(watch=False)  # la página aún no refleja el video recién abierto
    await c.enqueue(*_yt(YT1))
    assert await c.enqueue(*_yt(YT2)) is True
    assert len(tab.navigated) == 1 and len(c._queue) == 1
    c._queue_task.cancel()


async def test_al_terminar_pasa_al_siguiente(monkeypatch):
    from tvhub import controller
    monkeypatch.setattr(controller, "QUEUE_POLL", 0)
    monkeypatch.setattr(controller, "QUEUE_GRACE", 0)
    c, tab = _qctl(watch=True, ended=True)
    await c.enqueue(*_yt(YT1))
    await c.enqueue(*_yt(YT2))
    c._busy_until = 0
    c._tab.ended = True
    await asyncio.wait_for(c._queue_task, 2)
    assert [u.split("v=")[1] for u in tab.navigated] == ["dQw4w9WgXcQ", "aaaaaaaaaaa"]
    assert not c._queue


async def test_acciones_de_cola():
    c, tab = _qctl(watch=True)
    for u in (YT1, YT2):
        await c.enqueue(*_yt(u))
    await c._queue_action("move", 0, 1)
    assert "aaaaaaaaaaa" in c._queue[0].url
    await c._queue_action("move", 5, 0)  # fuera de rango: se ignora
    await c._queue_action("remove", 1)
    assert len(c._queue) == 1 and "aaaaaaaaaaa" in c._queue[0].url
    await c._queue_action("skip", 0)
    assert tab.navigated and not c._queue
    from tvhub.controller import MediaError
    with pytest.raises(MediaError):
        await c._queue_action("skip", 0)
    await c.enqueue(*_yt(YT1))
    await c._queue_action("clear", 0)
    assert not c._queue
    assert json.loads(c.state())["queue"] == []
    c._queue_task and c._queue_task.cancel()


async def test_api_cola(client):
    async def fake_enqueue(app_id, url):
        client.calls.append(("enqueue", url))
        return True

    client.server.app["ctl"].enqueue = fake_enqueue
    s = await _session(client)
    r = await client.post(f"/api/cast?s={s}", json={"url": YT1, "mode": "queue"})
    assert r.status == 200 and (await r.json())["queued"] is True
    r = await client.post(f"/api/cast?s={s}", data={"url": YT1, "mode": "queue"})
    assert r.status == 200
    r = await client.post(f"/api/cast?s={s}",
                          json={"url": "https://www.netflix.com/title/1", "mode": "queue"})
    assert r.status == 400


def test_paramount_se_presenta_como_x86():
    from tvhub.config import APPS_BY_ID
    from tvhub.controller import app_user_agent
    assert "Linux x86_64" in app_user_agent(APPS_BY_ID["paramount"])
    assert app_user_agent(APPS_BY_ID["netflix"]) is None
    assert app_user_agent(APPS_BY_ID["youtube"]) == APPS_BY_ID["youtube"].user_agent
