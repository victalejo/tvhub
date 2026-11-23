import pytest

from tvhub.system import chromium_major, wayland_ready
from tvhub.watchdog import needs_recovery

HOME = "http://127.0.0.1:8095/tv"


# --- versión de Chromium sin ejecutar Chromium (lento al arrancar la Pi) -------

@pytest.mark.parametrize("dpkg_out,major", [
    ("1:149.0.7827.114-1~deb13u1+rpt1", "149"),
    ("150.0.1.2-1", "150"),
])
def test_chromium_major_desde_dpkg(dpkg_out, major):
    assert chromium_major(dpkg_out) == major


@pytest.mark.parametrize("dpkg_out", ["", "basura", "1:"])
def test_chromium_major_invalido(dpkg_out):
    assert chromium_major(dpkg_out) is None


# --- esperar al escritorio Wayland --------------------------------------------

def test_wayland_listo_cuando_existe_el_socket(tmp_path):
    (tmp_path / "wayland-0").touch()
    assert wayland_ready(tmp_path, "wayland-0")


def test_wayland_no_listo_sin_socket(tmp_path):
    assert not wayland_ready(tmp_path, "wayland-0")


# --- vigilante: ¿la TV quedó en blanco o en error? ----------------------------

@pytest.mark.parametrize("url,title,tiles,expected", [
    (HOME, "TV Hub", 2, False),              # inicio sano
    (HOME, "", 0, True),                     # el caso real: /tv vacío tras reiniciar
    (HOME, "TV Hub", 0, True),               # cargó pero sin mosaicos
    ("about:blank", "", 0, True),
    ("chrome-error://chromewebdata/", "", 0, True),
    ("https://www.netflix.com/browse", "Netflix", 0, False),  # en una app: no tocar
    ("https://www.youtube.com/tv#/", "", 0, False),
])
def test_needs_recovery(url, title, tiles, expected):
    assert needs_recovery(url, title, tiles, HOME) is expected


# --- check_once: recupera solo cuando hace falta ------------------------------

class FakeTab:
    def __init__(self, probe):
        self.probe = probe
        self.navigated = []

    async def evaluate(self, expression):
        return self.probe

    async def navigate(self, url, user_agent):
        self.navigated.append(url)


async def test_check_once_recarga_inicio_vacio():
    from tvhub.watchdog import check_once
    tab = FakeTab(f'{{"url": "{HOME}", "title": "", "tiles": 0}}')
    assert await check_once(tab, HOME) is True
    assert tab.navigated == [HOME]


async def test_check_once_no_toca_netflix():
    from tvhub.watchdog import check_once
    tab = FakeTab('{"url": "https://www.netflix.com/watch/1", "title": "Netflix", "tiles": 0}')
    assert await check_once(tab, HOME) is False
    assert tab.navigated == []


async def test_check_once_respuesta_rara_no_rompe():
    from tvhub.watchdog import check_once
    tab = FakeTab(None)
    assert await check_once(tab, HOME) is False
