"""Browser tests for the web UI (UI-1..3). Opt-in:  GTULU_UI_TESTS=1 pytest tests/test_ui_smoke.py

Needs:  pip install playwright && playwright install chromium
"""
import json
import os
import threading
import urllib.request

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("GTULU_UI_TESTS") != "1",
    reason="browser tests are opt-in: set GTULU_UI_TESTS=1 (needs playwright + chromium)",
)
sync_api = pytest.importorskip("playwright.sync_api")

from gtulu.config import PresetStore  # noqa: E402
from gtulu.session import CombatSession  # noqa: E402
from gtulu.web_ui import create_server  # noqa: E402


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as pw:
        try:
            b = pw.chromium.launch(args=["--no-sandbox"])
        except Exception as exc:  # pragma: no cover
            pytest.skip(f"Chromium is not available: {exc}")
        yield b
        b.close()


@pytest.fixture()
def app(tmp_path):
    bg, icons = tmp_path / "bg", tmp_path / "icons"
    bg.mkdir()
    icons.mkdir()
    presets = PresetStore(tmp_path / "presets.json")
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    srv = create_server("127.0.0.1", 0, session=sess, presets=presets, bg_dir=bg, icons_dir=icons)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        yield {"url": f"http://127.0.0.1:{port}", "session": sess, "presets": presets}
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.fixture()
def page(browser):
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    pg = ctx.new_page()
    pg.set_default_timeout(8000)
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(f"pageerror: {e}"))
    pg.on("console", lambda m: pg.errors.append(f"console: {m.text}") if m.type == "error" else None)
    pg.on("dialog", lambda d: (pg.errors.append(f"native dialog: {d.message}"), d.dismiss()))
    yield pg
    ctx.close()


def post(app, path, body=None):
    req = urllib.request.Request(app["url"] + path, data=json.dumps(body or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def open_live(page, app):
    page.goto(app["url"] + "/")
    page.evaluate("switchView('live')")


def ready_hand(app, runes=("HE", "BE")):
    app["session"].new_combat(initial_em=25, has_e2=True)
    app["session"].submit_turn_draw(["A1", "S2", "P3", "A4"], *runes)


# ---------------------------------------------------------------- UI-3
def test_preset_names_render_as_plain_text(page, app):
    evil = '<img src=x onerror="window.__xss=1">'
    post(app, "/api/presets/save", {"name": evil, "initial_em": 5, "has_e2": True})
    page.goto(app["url"] + "/")
    page.wait_for_selector(".hub-pill")
    assert evil in page.inner_text(".hub-quick-loadout")
    assert page.locator(".hub-quick-loadout img").count() == 0

    page.evaluate("switchView('live')")
    page.wait_for_function("document.querySelectorAll('#presetSelect option').length > 1")
    assert evil in page.locator("#presetSelect option").all_inner_texts()

    page.evaluate("switchView('assets'); switchAssetsPane('loadouts')")
    page.wait_for_selector("#asPresetsList .icon-slot-card")
    assert evil in page.inner_text("#asPresetsList")
    assert page.locator("#asPresetsList img").count() == 0
    assert page.evaluate("window.__xss") is None
    assert page.errors == []


def test_markdown_links_cannot_inject_script(page, app):
    page.goto(app["url"] + "/")
    attrs = page.evaluate("""() => {
        const d = document.createElement('div');
        d.innerHTML = inlineMd('[x](https://a" onmouseover="window.__xss=1)');
        return d.querySelector('a') ? d.querySelector('a').getAttributeNames() : [];
    }""")
    assert "onmouseover" not in attrs
    assert page.evaluate("inlineMd('[x](javascript:alert(1))').includes('<a')") is False
    assert 'data-doc="docs/01_Architecture.md"' in page.evaluate("inlineMd('[docs](docs/)')")
    assert page.evaluate("window.__xss") is None


def test_card_picker_cannot_enter_a_fourth_copy(page, app):
    open_live(page, app)
    page.click("text=Start New Combat")
    page.wait_for_selector("#astButtons button")
    a1 = page.locator("#astButtons button").nth(0)               # A1
    assert "×3" in a1.inner_text()
    for _ in range(3):
        a1.click()
    assert a1.is_disabled() and "×0" in a1.inner_text()
    assert page.errors == []


def test_distinct_rune_pickers_disable_picked_runes(page, app):
    ready_hand(app, runes=("EX", "GL"))
    open_live(page, app)
    page.click('button[data-action="RUNE EX"]')                  # Expand -> pick 3 distinct runes
    page.wait_for_selector("#runeButtons button")
    first = page.locator("#runeButtons button").nth(0)           # AL
    first.click()
    assert first.is_disabled()
    assert "different" in page.inner_text("#runeHint")


def test_solver_exception_shows_a_toast(page, app):
    ready_hand(app)

    class Boom:
        def analyze(self, *_a, **_k):
            raise RuntimeError("boom in solver")

    app["session"].solver = Boom()
    open_live(page, app)
    page.click("#analyzeBtn")
    page.wait_for_selector(".toast-error")
    assert "boom in solver" in page.inner_text(".toast-error")


def test_every_view_loads_without_errors(page, app):
    ready_hand(app)
    page.goto(app["url"] + "/")
    for view in ("live", "train", "ana", "db", "assets", "changelog", "hub"):
        page.evaluate(f"switchView('{view}')")
        page.wait_for_timeout(400)
    assert page.errors == []
