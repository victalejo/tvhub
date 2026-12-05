import pytest

from tvhub.commands import (
    BrowserAction,
    browser_action,
    parse_message,
)
from tvhub.config import app_for_url

# --- parse_message: validación de lo que manda el celular ---------------------

def test_parse_key_valida():
    cmd = parse_message({"t": "key", "k": "up"})
    assert cmd.kind == "key" and cmd.value == "up"


@pytest.mark.parametrize("raw", [
    {"t": "key", "k": "rm -rf"},
    {"t": "key"},
    {"t": "nada"},
    {},
    "texto",
    {"t": "app", "id": "inexistente"},
    {"t": "vol", "d": "loud"},
])
def test_parse_rechaza_invalidos(raw):
    with pytest.raises(ValueError):
        parse_message(raw)


def test_parse_move_limita_desplazamiento():
    cmd = parse_message({"t": "move", "dx": 99999, "dy": -99999})
    assert cmd.value == (200, -200)


def test_parse_move_rechaza_no_numeros():
    with pytest.raises(ValueError):
        parse_message({"t": "move", "dx": "a", "dy": 1})


def test_parse_text_recorta_largo():
    cmd = parse_message({"t": "text", "s": "x" * 5000})
    assert len(cmd.value) == 500


def test_parse_app_conocida():
    assert parse_message({"t": "app", "id": "youtube"}).value == "youtube"


# --- browser_action: qué hacer en el navegador según la app --------------------

def test_flecha_es_tecla_sin_app():
    act = browser_action("up", None)
    assert act == BrowserAction("key", ("ArrowUp", "ArrowUp", 38))


def test_atras_en_youtube_es_escape():
    assert browser_action("back", "youtube") == BrowserAction("key", ("Escape", "Escape", 27))


def test_atras_en_netflix_es_historial():
    assert browser_action("back", "netflix") == BrowserAction("history_back", None)


def test_playpause_en_netflix_es_espacio():
    assert browser_action("playpause", "netflix").payload[0] == " "


def test_playpause_en_youtube_es_tecla_multimedia():
    assert browser_action("playpause", "youtube").payload[0] == "MediaPlayPause"


@pytest.mark.parametrize("key", ["up", "down", "left", "right", "ok"])
def test_netflix_usa_navegacion_espacial(key):
    assert browser_action(key, "netflix") == BrowserAction("spatial", key)


@pytest.mark.parametrize("app", ["hbo", "paramount"])
@pytest.mark.parametrize("key", ["up", "ok"])
def test_hbo_y_paramount_usan_navegacion_espacial(app, key):
    assert browser_action(key, app) == BrowserAction("spatial", key)


@pytest.mark.parametrize("app", ["hbo", "paramount"])
def test_hbo_y_paramount_atras_es_historial_y_pausa_espacio(app):
    assert browser_action("back", app) == BrowserAction("history_back", None)
    assert browser_action("playpause", app).payload[0] == " "


def test_youtube_usa_teclas_nativas():
    assert browser_action("up", "youtube").kind == "key"


def test_home_vuelve_al_inicio():
    assert browser_action("home", None) == BrowserAction("home", None)


# --- app_for_url: detectar app por la URL actual -------------------------------

@pytest.mark.parametrize("url,app", [
    ("https://www.youtube.com/tv#/browse", "youtube"),
    ("https://www.netflix.com/watch/123", "netflix"),
    ("https://play.hbomax.com/page/urn:hbo:page:home", "hbo"),
    ("https://auth.hbomax.com/login", "hbo"),
    ("https://www.paramountplus.com/co/home/", "paramount"),
    ("https://hbomax.com.evil.com/", None),
    ("http://127.0.0.1:8095/tv", None),
    ("https://evil.com/?youtube.com", None),
    ("", None),
])
def test_app_for_url(url, app):
    assert app_for_url(url) == app


# --- media: control de reproducción --------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ({"t": "media", "a": "playpause"}, ("playpause", 0)),
    ({"t": "media", "a": "status"}, ("status", 0)),
    ({"t": "media", "a": "seek", "s": -10}, ("seek", -10)),
    ({"t": "media", "a": "seek", "s": 99999}, ("seek", 600)),
    ({"t": "media", "a": "seekto", "s": 125.6}, ("seekto", 125)),
    ({"t": "media", "a": "seekto", "s": -5}, ("seekto", 0)),
    ({"t": "media", "a": "next"}, ("next", 0)),
    ({"t": "media", "a": "subs"}, ("subs", 0)),
    ({"t": "media", "a": "skip"}, ("skip", 0)),
])
def test_parse_media(raw, expected):
    cmd = parse_message(raw)
    assert cmd.kind == "media" and cmd.value == expected


@pytest.mark.parametrize("raw", [
    {"t": "media"},
    {"t": "media", "a": "eval"},
    {"t": "media", "a": "seek", "s": "10"},
    {"t": "media", "a": "seek", "s": True},
])
def test_parse_media_rechaza_invalidos(raw):
    with pytest.raises(ValueError):
        parse_message(raw)
