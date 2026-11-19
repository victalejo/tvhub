import asyncio

from tvhub.pointer import Pointer


class FakeTab:
    """Simula Chromium: cada comando tarda como en la Pi real."""

    def __init__(self, delay: float = 0.02) -> None:
        self.delay = delay
        self.calls: list[tuple[str, dict]] = []

    async def send(self, method: str, params: dict | None = None) -> dict:
        await asyncio.sleep(self.delay)
        self.calls.append((method, params or {}))
        if method == "Page.getLayoutMetrics":
            return {"cssVisualViewport": {"clientWidth": 1920, "clientHeight": 1080}}
        return {}

    async def evaluate(self, expression: str):
        await asyncio.sleep(self.delay)
        self.calls.append(("Runtime.evaluate", {"expression": expression}))

    def moves(self) -> list[dict]:
        return [p for m, p in self.calls
                if m == "Input.dispatchMouseEvent" and p.get("type") == "mouseMoved"]


async def test_junta_movimientos_rapidos():
    tab = FakeTab()
    p = Pointer(tab)
    for _ in range(60):
        p.queue_move(2, 1)
    await p.flush()
    moves = tab.moves()
    assert len(moves) < 10, "debe juntar movimientos, no enviar 60"
    assert moves[-1]["x"] == 960 + 120 and moves[-1]["y"] == 540 + 60


async def test_no_sale_de_la_pantalla():
    tab = FakeTab(delay=0)
    p = Pointer(tab)
    p.queue_move(10_000, -10_000)
    await p.flush()
    last = tab.moves()[-1]
    assert (last["x"], last["y"]) == (1919, 0)


async def test_mide_la_pantalla_una_vez():
    tab = FakeTab(delay=0)
    p = Pointer(tab)
    for _ in range(5):
        p.queue_move(1, 0)
        await p.flush()
    metrics = [m for m, _ in tab.calls if m == "Page.getLayoutMetrics"]
    assert len(metrics) == 1


async def test_clic_aplica_movimiento_pendiente_primero():
    tab = FakeTab()
    p = Pointer(tab)
    p.queue_move(50, 0)
    await p.click()
    clicks = [prm for m, prm in tab.calls
              if m == "Input.dispatchMouseEvent" and prm.get("type") == "mousePressed"]
    assert clicks and clicks[0]["x"] == 1010
