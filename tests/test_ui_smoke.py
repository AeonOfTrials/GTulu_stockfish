"""Browser tests for the web UI (UI-1..3). Opt-in:  GTULU_UI_TESTS=1 pytest tests/test_ui_smoke.py

Needs:  pip install playwright && playwright install chromium
"""
import json
import os
import threading
import time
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


def wait_until(page, js_expression, timeout=8.0):
    """Poll a JS expression through page.evaluate (page.wait_for_function needs eval, which the page's CSP forbids).

    An expression that throws (an element the view has not rendered yet) counts as "not true yet"."""
    deadline = time.time() + timeout
    last_error = None
    while time.time() < deadline:
        try:
            if page.evaluate(js_expression):
                return
        except sync_api.Error as exc:
            last_error = exc
        page.wait_for_timeout(50)
    raise AssertionError(f"timed out waiting for: {js_expression}" + (f" (last error: {last_error})" if last_error else ""))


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
    wait_until(page, "document.querySelectorAll('#presetSelect option').length > 1")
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


# ---------------------------------------------------------------- UI-2
class SlowSolver:
    """Pretends to search until the time limit (or a cancel) so the UI stays in its 'Thinking...' state."""

    def analyze(self, _state, _cfg, _obj, opts, token=None):
        import time
        from types import SimpleNamespace
        end = time.time() + opts.time_limit_ms / 1000.0
        while time.time() < end and not (token and token.is_cancelled()):
            time.sleep(0.02)
        return SimpleNamespace(ranked_actions=[], completed_pass=1, exact_turn_solved=False,
                               cancelled=bool(token and token.is_cancelled()), nodes_visited=0, tt_hits=0, elapsed_ms=0.0)


def start_slow_search(page, app, think_ms=6000):
    ready_hand(app)
    app["session"].solver = SlowSolver()
    open_live(page, app)
    page.fill("#cfgMs", str(think_ms))
    page.click("#analyzeBtn")
    wait_until(page, "document.getElementById('phaseBadge').textContent.includes('Thinking')")


def set_hidden(page, hidden):
    page.evaluate("""(h) => {
        Object.defineProperty(document, 'hidden', {configurable: true, get: () => h});
        Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => (h ? 'hidden' : 'visible')});
        document.dispatchEvent(new Event('visibilitychange'));
    }""", hidden)


def test_hand_click_registers_while_a_search_is_running(page, app):
    start_slow_search(page, app)
    a1 = page.locator('#handAstBox button[data-action="PLAY A1"]')
    box = a1.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.wait_for_timeout(700)                      # spans several 250 ms polls
    page.mouse.up()
    wait_until(page, "document.querySelectorAll('#orbitBox .slot.filled-A').length === 1")
    assert any(e["event"] == "PLAY A1" for e in app["session"].snapshot_dict()["turn_log"])


def test_board_nodes_survive_polls_while_searching(page, app):
    start_slow_search(page, app)
    page.evaluate("document.querySelector('#handAstBox button').dataset.tag = 'mine'")
    page.evaluate("document.querySelector('#orbitBox .slot').dataset.tag = 'mine'")
    page.wait_for_timeout(1000)
    assert page.evaluate("document.querySelector('#handAstBox button').dataset.tag") == "mine"
    assert page.evaluate("document.querySelector('#orbitBox .slot').dataset.tag") == "mine"


def test_state_polling_pauses_while_the_tab_is_hidden(page, app):
    start_slow_search(page, app)
    seen = []
    page.on("request", lambda r: seen.append(r.url) if r.url.endswith("/api/state") else None)
    set_hidden(page, True)
    page.wait_for_timeout(500)
    seen.clear()
    page.wait_for_timeout(1200)
    assert seen == []
    set_hidden(page, False)
    page.wait_for_timeout(700)
    assert len(seen) >= 1


def test_training_status_polling_pauses_while_the_tab_is_hidden(page, app):
    fake = {"running": True, "exit_code": None, "config": {}, "meta": {"phase": "simulating", "round": 1},
            "metrics": {"cpu_pct": None, "cpu_cores": 1, "sys_ram_pct": None, "proc_ram_mb": None,
                        "error_count": 0, "recent_errors": [], "elapsed_sec": 5},
            "logs": ["[Hub] fake run"]}
    calls = []
    page.route("**/api/train/status", lambda route: (calls.append(1), route.fulfill(json=fake)))
    page.goto(app["url"] + "/")
    page.evaluate("switchView('train')")
    page.wait_for_timeout(1600)
    assert len(calls) >= 2                          # polling while visible
    set_hidden(page, True)
    page.wait_for_timeout(500)
    calls.clear()
    page.wait_for_timeout(2500)
    assert calls == []
    set_hidden(page, False)
    page.wait_for_timeout(700)
    assert len(calls) >= 1
    assert page.errors == []


# ---------------------------------------------------------------- UI-1
CUSTOM_SETUP = {"initial_em": 40, "has_e2": False, "atk": 220, "def_stat": 120, "base_tentacle_dmg": 50,
                "tentacle_dmg_bonus_pct": 0.25, "horizon_turns": 4, "mode": "hits"}


def form_values(page):
    return page.evaluate("""() => Object.fromEntries(
        ['cfgEm','cfgTent','cfgTentPct','cfgAtk','cfgDef','cfgHorizon','cfgMode'].map(id => [id, document.getElementById(id).value])
        .concat([['cfgE2', document.getElementById('cfgE2').checked], ['cfgMirror', document.getElementById('cfgMirror').checked]]))""")


def test_form_shows_the_running_combats_setup_after_a_reload(page, app):
    app["session"].new_combat(**CUSTOM_SETUP)
    open_live(page, app)
    wait_until(page, "document.getElementById('cfgEm').value === '40'")
    f = form_values(page)
    assert (f["cfgEm"], f["cfgE2"], f["cfgAtk"], f["cfgDef"], f["cfgTent"], f["cfgTentPct"], f["cfgHorizon"], f["cfgMode"]) == \
           ("40", False, "220", "120", "50", "25", "4", "hits")
    pill = page.inner_text("#cfgPill")
    assert "EM 40" in pill and "no E2" in pill and "4T" in pill and "Max hits" in pill
    assert not page.is_visible("#cfgDirtyBadge")
    assert page.errors == []


def test_unapplied_changes_badge_and_edits_survive_polling(page, app):
    start_slow_search(page, app, think_ms=5000)                    # polls every 250 ms
    wait_until(page, "document.getElementById('cfgEm').value === '25'")
    assert not page.is_visible("#cfgDirtyBadge")
    page.fill("#cfgEm", "3")
    assert page.is_visible("#cfgDirtyBadge")
    page.wait_for_timeout(900)                                     # several polls must not overwrite the field
    assert page.input_value("#cfgEm") == "3"
    page.fill("#cfgEm", "25")                                      # back to the running setup -> nothing unapplied
    assert not page.is_visible("#cfgDirtyBadge")


def test_mirror_is_ticked_automatically_above_50_em(page, app):
    open_live(page, app)
    wait_until(page, "document.getElementById('cfgEm').value !== ''")
    page.fill("#cfgEm", "60")
    assert page.is_checked("#cfgMirror") and page.is_disabled("#cfgMirror")
    page.fill("#cfgEm", "30")
    assert page.is_enabled("#cfgMirror")


def test_start_new_combat_asks_before_discarding_a_combat_in_progress(page, app):
    ready_hand(app)                                                # a hand has been entered: a combat is in progress
    open_live(page, app)
    wait_until(page, "document.getElementById('handAstBox').children.length > 0")
    page.click("text=Start New Combat")
    page.wait_for_selector(".app-modal .modal-box")
    assert "Start a new combat?" in page.inner_text(".app-modal .modal-box")
    page.keyboard.press("Escape")                                  # keep playing
    assert page.locator(".app-modal").count() == 0
    assert app["session"].snapshot_dict()["can_undo"] is True
    page.click("text=Start New Combat")
    page.click(".app-modal .btn-danger")                           # discard and start new
    wait_until(page, "document.querySelectorAll('#astButtons button').length > 0")
    assert app["session"].snapshot_dict()["can_undo"] is False


def test_loading_a_save_puts_its_setup_into_the_form(page, app):
    app["session"].new_combat(**CUSTOM_SETUP)
    saved = app["session"].export_json()
    app["session"].new_combat()                                    # back to the defaults
    open_live(page, app)
    wait_until(page, "document.getElementById('cfgEm').value === '25'")
    page.fill("#cfgAtk", "999")                                    # a pending edit that the import should replace
    page.set_input_files("#loadFile", {"name": "save.json", "mimeType": "application/json", "buffer": saved.encode()})
    wait_until(page, "document.getElementById('cfgEm').value === '40'")
    assert page.input_value("#cfgAtk") == "220" and page.input_value("#cfgHorizon") == "4"
    assert not page.is_visible("#cfgDirtyBadge")


# ---------------------------------------------------------------- UI-4 (found while reviewing v0.2.3)
def test_roadmap_tether_goes_to_the_card_not_to_the_canvas_edge(page, app):
    page.goto(app["url"] + "/")
    page.evaluate("switchView('changelog')")
    page.wait_for_timeout(800)
    page.evaluate("while (rmNodes[rmSelectedIdx].dir < 0) stepRoadmap(-1)")    # a node whose card hangs below it
    page.wait_for_timeout(900)
    top_alpha = page.evaluate("""() => {
        const ctx = document.getElementById('rmCanvas').getContext('2d');
        const p = rmLastProj[rmSelectedIdx], d = window.devicePixelRatio || 1;
        const strip = ctx.getImageData(Math.max(0, Math.round(p.sx * d) - 2), 1, 5, 4).data;   // just under the top edge, above the node
        let m = 0;
        for (let i = 3; i < strip.length; i += 4) m = Math.max(m, strip[i]);
        return m;
    }""")
    assert top_alpha == 0


# ---------------------------------------------------------------- UI-BL (best line card, ENG-PV, ARCH-1)
def line_position(app):
    """The position of test_solver_discovers_orbit_split_with_e2: the best line is A3 A3 GL (3 EM, E2) A3 = 15 hits."""
    sess = app["session"]
    sess.new_combat(initial_em=3, has_e2=True, mode="hits", horizon_turns=1)
    sess.submit_turn_draw(["A2", "A3", "A3", "S5"], "GL", "DI")
    return sess


def test_best_line_card_shows_the_line_its_numbers_and_the_math(page, app):
    line_position(app).analyze_current(time_limit_ms=2000)
    open_live(page, app)
    page.wait_for_selector("#bestLine .step-chip")
    assert page.locator("#bestLine .step-chip b").all_inner_texts() == ["A3", "A3", "GL", "A3"]
    assert "15 hits" in page.inner_text("#bestLine .step-end")
    assert page.locator("#bestLine .step-end.forbidden").count() == 1
    assert "exact" in page.inner_text("#bestLine .badge.live")
    assert "100.0%" in page.inner_text("#bestLine")                       # P(15 hits)

    assert page.locator("#bestLine .math-box").count() == 0
    page.click("#showMathBtn")
    math = page.inner_text("#bestLine .math-box")
    assert "Hits: 3 base + 6 (same Brilliance) + 6 (same Asterism)" in math and "15 hits" in math
    assert "E2 discount applied" in math                                   # the Gleam step
    page.click("#showMathBtn")
    assert page.locator("#bestLine .math-box").count() == 0
    assert page.errors == []


def test_hand_cards_carry_the_engine_ranking(page, app):
    line_position(app).analyze_current(time_limit_ms=2000)
    open_live(page, app)
    page.wait_for_selector("#bestLine")
    assert page.locator('#handAstBox button[data-action="PLAY A3"] .mark-best').count() == 2      # ★ on both copies of A3
    assert page.locator("#handAstBox .mark-best").count() == 2                                     # and nowhere else
    assert page.locator("#handAstBox .mark:not(.mark-best)").count() >= 1                          # #2 / #3 badges


def test_apply_line_plays_the_whole_turn(page, app):
    line_position(app).analyze_current(time_limit_ms=2000)
    open_live(page, app)
    page.wait_for_selector("#applyLineBtn:not([disabled])")
    page.click("#applyLineBtn")
    wait_until(page, "document.getElementById('finalSummary') !== null")
    assert "15-Hit Forbidden Pursuits: 1" in page.inner_text("#finalSummary")
    events = [e["event"] for e in app["session"].snapshot_dict()["turn_log"]]
    assert events == ["PLAY A3", "PLAY A3", "RUNE GL", "PLAY A3"]
    assert page.errors == []


def test_alternative_lines_can_be_inspected_and_played(page, app):
    line_position(app).analyze_current(time_limit_ms=2000)
    open_live(page, app)
    page.wait_for_selector("#altLines .alt-row")
    row = page.locator("#altLines .alt-row").first
    assert row.locator(".alt-rank").inner_text() == "2" or row.locator(".alt-rank").inner_text() == "1"   # a tie shares rank 1
    assert "%" in row.locator(".alt-delta").inner_text()
    row.get_by_text("Details").click()
    assert page.locator("#altLines .alt-detail .bl-stat").count() >= 4
    action = row.locator("button[data-action]").get_attribute("data-action")
    row.locator("button[data-action]").click()
    wait_until(page, "document.querySelectorAll('#orbitBox .slot[class*=filled]').length === 1")
    assert app["session"].snapshot_dict()["turn_log"][-1]["event"] == action
    assert page.errors == []


def test_two_cards_in_the_orbit_preview_the_third(page, app):
    app["session"].new_combat(initial_em=25, has_e2=True)
    app["session"].submit_turn_draw(["A1", "A1", "A1", "S2"], "GL", "DI")
    app["session"].play_action("PLAY A1")
    app["session"].play_action("PLAY A1")
    open_live(page, app)
    page.wait_for_selector('#handAstBox button[data-action="PLAY A1"] .cand')
    a1 = page.locator('#handAstBox button[data-action="PLAY A1"] .cand')
    assert a1.inner_text().startswith("15 hits") and "forbidden" in a1.get_attribute("class")
    assert page.locator('#handAstBox button[data-action="PLAY S2"] .cand').inner_text().startswith("3 hits")


def test_analyze_button_end_to_end_shows_the_line(page, app):
    line_position(app)
    open_live(page, app)
    wait_until(page, "!document.getElementById('analyzeBtn').disabled")
    page.click("#analyzeBtn")
    wait_until(page, "document.querySelectorAll('#bestLine .step-chip').length >= 4", timeout=15.0)
    assert page.locator("#bestLine .step-chip b").all_inner_texts() == ["A3", "A3", "GL", "A3"]
    assert page.errors == []


# ---------------------------------------------------------------- loadouts (hub pills, dropdown, Save)
def test_clicking_a_hub_loadout_starts_a_combat_with_it(page, app):
    post(app, "/api/presets/save", {"name": "Hub pick", "initial_em": 60, "has_mirror": True, "has_e2": False, "atk": 200,
                                    "def_stat": 110, "mode": "dmg", "horizon_turns": 3, "base_tentacle_dmg": 5,
                                    "tentacle_dmg_bonus_pct": 0.1})
    page.goto(app["url"] + "/")
    page.wait_for_selector(".hub-pill")
    page.locator(".hub-pill", has_text="Hub pick").click()
    wait_until(page, "document.getElementById('cfgPill') !== null && document.getElementById('cfgPill').textContent.includes('EM 60')")
    cfg = app["session"].snapshot_dict()["cfg"]
    assert (cfg["initial_etched_memory"], cfg["has_e2"], cfg["has_mirror"], cfg["atk"], cfg["def_stat"]) == (60, False, True, 200, 110)
    assert app["session"].snapshot_dict()["horizon_turns"] == 3
    assert page.errors == []


def test_choosing_a_loadout_fills_the_form_without_starting_a_combat(page, app):
    open_live(page, app)
    wait_until(page, "document.querySelectorAll('#presetSelect option').length > 2")
    page.select_option("#presetSelect", value="1")                     # 'Mirror 65 + Tentacle Team (E2)'
    assert page.input_value("#cfgEm") == "60" and page.input_value("#cfgTent") == "100" and page.input_value("#cfgTentPct") == "50"
    assert page.is_checked("#cfgMirror") and page.is_visible("#cfgDirtyBadge")
    assert app["session"].snapshot_dict()["cfg"]["initial_etched_memory"] == 25          # nothing started yet
    page.click("#startCombatBtn")
    wait_until(page, "document.getElementById('cfgPill').textContent.includes('EM 60')")
    assert not page.is_visible("#cfgDirtyBadge")


def test_saving_a_loadout_from_the_live_view(page, app):
    open_live(page, app)
    wait_until(page, "document.getElementById('savePresetBtn') !== null")
    page.fill("#cfgEm", "33")
    page.click("#savePresetBtn")
    page.wait_for_selector(".app-modal .modal-input")
    page.fill(".app-modal .modal-input", "My 33 EM loadout")
    page.keyboard.press("Enter")
    page.wait_for_selector(".toast-ok")
    assert any(p["name"] == "My 33 EM loadout" and p["initial_em"] == 33 for p in app["presets"].list_presets())
    wait_until(page, "[...document.querySelectorAll('#presetSelect option')].some(o => o.textContent === 'My 33 EM loadout')")
    assert page.errors == []
