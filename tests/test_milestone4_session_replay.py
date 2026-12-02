import json
import threading
import time
import urllib.request

import gtulu as g
from gtulu.replay_solver import solve_fixed_seed
from gtulu.session import CombatSession
from gtulu.web_ui import create_server


def test_session_full_turn_workflows_and_undo(tmp_path):
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    sess.new_combat(initial_em=25, has_e2=True, mode="dmg", time_limit_ms=200)
    assert sess.phase == "awaiting_turn_draw"

    sess.submit_turn_draw(["A1", "S2", "P3", "A4"], "HE", "AL")
    assert sess.phase == "ready"

    analysis = sess.analyze_current()
    assert len(analysis["ranked"]) > 0

    sess.play_action("RUNE HE")
    assert sess.phase == "awaiting_herald"
    ranked_h = sess.rank_herald_options(["GL", "DI", "BE"])
    assert len(ranked_h) == 3
    sess.resolve_herald(ranked_h[0]["rune"])
    assert sess.phase == "ready"

    assert sess.undo() is True
    assert sess.phase == "awaiting_herald"
    assert sess.undo() is True
    assert sess.phase == "ready"

    saved = sess.export_json()
    sess2 = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    sess2.import_json(saved)
    assert sess2.state.etched_memory == sess.state.etched_memory
    assert sess2.phase == "ready"


def test_web_ui_http_api(tmp_path):
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    srv = create_server("127.0.0.1", 0, session=sess)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/") as r:
            assert r.status == 200
            assert b"GTulu-Stockfish" in r.read()

        req = urllib.request.Request(
            f"{base}/api/draw_turn",
            data=json.dumps({"cards": ["A2", "A3", "A3", "S5"], "r0": "GL", "r1": "DI"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            assert r.status == 200

        req_a = urllib.request.Request(
            f"{base}/api/analyze",
            data=json.dumps({"time_limit_ms": 200}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_a) as r:
            ans = json.loads(r.read().decode())
            assert len(ans["ranked"]) > 0
    finally:
        srv.shutdown()
        srv.server_close()


def test_replay_fixed_seed_runs():
    res = solve_fixed_seed(seed=42, initial_em=20, has_e2=True, time_limit_ms=60)
    assert res["total_dmg"] > 100000.0
    assert res["total_hits"] >= 18


def test_horizon_modes_1_to_6_and_book_continuation(tmp_path):
    cfg = g.Config()
    cfg.init_base_tentacle_dmg = 0.0
    solver = g.ExpectimaxSolver()
    opts = g.SearchOptions()
    opts.time_limit_ms = 300

    s1 = g.create_initial_state(cfg)
    g.apply_manual_draw(s1, [g.str_to_card(c) for c in ["A1", "A1", "A1", "P1", "P1", "P1"]])

    r_1turn = solver.analyze(s1, cfg, g.ObjectiveSpec.max_dmg(1), opts)
    assert r_1turn.ranked_actions[0].action.to_string() == "PLAY A1"

    r_6turn = solver.analyze(s1, cfg, g.ObjectiveSpec.max_dmg(6), opts)
    assert r_6turn.ranked_actions[0].action.to_string() == "PLAY P1"

    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    sess.new_combat(initial_em=10, horizon_turns=2, time_limit_ms=300)
    sess.submit_turn_draw(["A1", "A1", "A1", "S2"], "GL", "DI")
    sess.start_background_analysis(time_limit_ms=250)
    deadline = time.time() + 3.0
    while sess.snapshot_dict()["searching"] and time.time() < deadline:
        time.sleep(0.03)
    snap = sess.snapshot_dict()
    assert snap["searching"] is False
    assert snap["analysis"] is not None
    assert len(snap["analysis"]["ranked"]) > 0

    for c in ["A1", "A1", "A1"]:
        sess.play_action(f"PLAY {c}")
    assert sess.phase == "awaiting_turn_draw"
    sess.submit_turn_draw(["S1", "S1", "S1", "P2"], "BE", "AL")
    for c in ["S1", "S1", "S1"]:
        sess.play_action(f"PLAY {c}")
    assert sess.phase == "finished"