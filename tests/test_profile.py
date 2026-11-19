import json

from tvhub.system import prepare_profile


def test_bloquea_permisos_y_traduccion_sin_borrar_lo_demas(tmp_path):
    prefs = tmp_path / "Default" / "Preferences"
    prefs.parent.mkdir(parents=True)
    prefs.write_text(json.dumps({
        "netflix_algo": 1,
        "profile": {"name": "TV", "default_content_setting_values": {"cookies": 1}},
    }))
    prepare_profile(tmp_path)
    data = json.loads(prefs.read_text())
    assert data["netflix_algo"] == 1
    assert data["profile"]["name"] == "TV"
    values = data["profile"]["default_content_setting_values"]
    assert values["cookies"] == 1
    assert values["notifications"] == 2 and values["geolocation"] == 2
    assert data["translate"]["enabled"] is False


def test_crea_preferencias_si_no_existen(tmp_path):
    prepare_profile(tmp_path)
    data = json.loads((tmp_path / "Default" / "Preferences").read_text())
    assert data["translate"]["enabled"] is False


def test_recrea_si_el_archivo_esta_roto(tmp_path):
    prefs = tmp_path / "Default" / "Preferences"
    prefs.parent.mkdir(parents=True)
    prefs.write_text("{roto")
    prepare_profile(tmp_path)
    assert json.loads(prefs.read_text())["translate"]["enabled"] is False
