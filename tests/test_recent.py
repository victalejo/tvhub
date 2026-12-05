import json

import pytest
from aiohttp.test_utils import TestClient, TestServer

from tvhub import server
from tvhub.commands import parse_message
from tvhub.controller import Controller
from tvhub.recent import RecentStore, resumable

YT = "https://www.youtube.com/tv#/watch?v=dQw4w9WgXcQ"
NF = "https://www.netflix.com/watch/80100172?trackId=1"


@pytest.mark.parametrize("url,app", [
    (YT, "youtube"),
    ("https://www.youtube.com/tv#/", None),
    ("https://www.youtube.com/tv#/search?q=x", None),
    (NF, "netflix"),
    ("https://www.netflix.com/co/title/80100172", "netflix"),
    ("https://www.netflix.com/browse", None),
    ("https://www.netflix.com/login", None),
    ("https://play.hbomax.com/", None),
    ("https://play.hbomax.com/player/urn:hbo:episode:abc", "hbo"),
    ("https://www.paramountplus.com/login/", None),
    ("https://www.paramountplus.com/shows/x/video/abc/", "paramount"),
    ("http://www.netflix.com/watch/1", None),
    ("https://evil.example/watch/1", None),
    ("http://127.0.0.1:8095/tv", None),
])
def test_resumable(url, app):
    assert resumable(url) == app


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr("tvhub.config.CONFIG_DIR", tmp_path)
    return RecentStore()


def test_guarda_y_lee(store, tmp_path):
    assert store.record("youtube", YT, "Mi video")
    assert store.get("youtube") == YT
    assert store.items()[0]["title"] == "Mi video"
    assert oct((tmp_path / "recent.json").stat().st_mode & 0o777) == "0o600"


def test_no_guarda_lo_que_no_se_retoma(store):
    assert not store.record("netflix", "https://www.netflix.com/browse")
    assert not store.record("youtube", NF)  # URL de otra app
    assert store.items() == []


def test_misma_url_no_reescribe(store):
    assert store.record("youtube", YT, "A")
    assert not store.record("youtube", YT, "A")
    assert store.record("youtube", YT, "B")


def test_mas_reciente_primero(store, monkeypatch):
    t = iter([100, 200])
    monkeypatch.setattr("tvhub.recent.time.time", lambda: next(t))
    store.record("youtube", YT)
    store.record("netflix", NF)
    assert [e["id"] for e in store.items()] == ["netflix", "youtube"]


def test_archivo_corrupto_o_manipulado(store, tmp_path):
    (tmp_path / "recent.json").write_text("{no es json")
    assert store.items() == [] and store.get("youtube") is None
    (tmp_path / "recent.json").write_text(json.dumps(
        {"netflix": {"url": "https://evil.example/watch/1", "ts": 1}, "youtube": 5}))
    assert store.get("netflix") is None and store.items() == []


def test_parse_resume():
    assert parse_message({"t": "resume", "id": "netflix"}).value == "netflix"
    with pytest.raises(ValueError):
        parse_message({"t": "resume", "id": "nada"})


class _Tab:
    def __init__(self, url="", title=""):
        self.url, self.title, self.nav, self.pressed = url, title, [], []

    async def evaluate(self, expr):
        return json.dumps({"u": self.url, "t": self.title})

    async def navigate(self, url, ua):
        self.nav.append((url, ua))

    async def press(self, *a):
        self.pressed.append(a)

    async def send(self, *a, **k):
        return {}


async def test_al_salir_recuerda_lo_que_veia(store):
    tab = _Tab(NF, "Dark — Netflix")
    ctl = Controller(tab, store)
    await ctl.go_home()
    assert store.get("netflix") == NF
    assert store.items()[0]["title"] == "Dark — Netflix"


async def test_no_recuerda_la_portada(store):
    ctl = Controller(_Tab("https://www.netflix.com/browse"), store)
    await ctl.go_home()
    assert store.items() == []


async def test_cast_queda_guardado_y_resume_navega(store):
    tab = _Tab("http://127.0.0.1:8095/tv")
    ctl = Controller(tab, store)
    await ctl.cast("netflix", NF)
    assert store.get("netflix") == NF
    tab.nav.clear()
    await ctl.resume("netflix")
    assert tab.nav[0][0] == NF


async def test_resume_sin_historial_abre_la_app(store):
    tab = _Tab()
    await Controller(tab, store).resume("netflix")
    assert tab.nav[0][0] == "https://www.netflix.com/browse"


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setattr("tvhub.config.CONFIG_DIR", tmp_path)
    (tmp_path / "config.json").write_text(json.dumps({"token": "llave-secreta"}))
    app = server.build_app(start_chromium=False)
    app["ctl"].recent.record("netflix", NF, "Dark")
    c = TestClient(TestServer(app))
    await c.start_server()
    yield c
    await c.close()


async def test_recent_api_exige_sesion_pero_no_a_la_pi(client):
    r = await client.get("/api/recent")
    assert r.status == 200  # petición local (la propia Pi)
    assert (await r.json())["recent"] == [
        {"id": "netflix", "name": "Netflix", "color": "#e50914", "title": "Dark"}]
    r = await client.get("/api/recent", headers={"X-Forwarded-For": "8.8.8.8"})
    assert r.status == 403


async def test_resume_api_rechaza_otro_origen_y_app_mala(client):
    r = await client.post("/api/resume/netflix", headers={"Origin": "https://evil.example"})
    assert r.status == 403
    r = await client.post("/api/resume/nada",
                          headers={"Origin": f"http://{client.host}:{client.port}"})
    assert r.status == 404


@pytest.mark.parametrize("title,app,expected", [
    ("Dark — Netflix", "Netflix", "Dark"),
    ("Netflix", "Netflix", ""),
    ("YouTube on TV", "YouTube", ""),
    ("Rick Astley - Never Gonna Give You Up - YouTube", "YouTube", "Rick Astley — Never Gonna Give You Up"),
    ("Sin separador", "Netflix", "Sin separador"),
])
def test_clean_title(title, app, expected):
    from tvhub.recent import clean_title
    assert clean_title(title, app) == expected
