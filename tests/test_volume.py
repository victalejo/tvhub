import pytest

from tvhub.system import Volume, parse_volume


@pytest.mark.parametrize("out,expected", [
    ("Volume: 0.40\n", Volume(40, False)),
    ("Volume: 0.45 [MUTED]\n", Volume(45, True)),
    ("Volume: 1.00", Volume(100, False)),
    ("Volume: 0.055", Volume(6, False)),
])
def test_parse_volume(out, expected):
    assert parse_volume(out) == expected


@pytest.mark.parametrize("out", ["", "basura", "Volume: x"])
def test_parse_volume_invalido(out):
    assert parse_volume(out) is None
