"""ENG-PV on the Python side: rows carry their lines, ties and deltas; lines can be applied; previews for the 3rd card."""
import json
import time

import pytest

import gtulu as g
from gtulu.config import KnowledgeCache, config_signature, make_objective
from gtulu.session import CombatSession


def _session(tmp_path, cards=("A1", "S2", "P3", "A4"), runes=("HE", "GL")):
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    sess.new_combat(initial_em=25, has_e2=True)
    sess.submit_turn_draw(list(cards), *runes)
    return sess


def test_ranked_rows_carry_lines_ties_and_deltas(tmp_path):
    sess = _session(tmp_path)
    res = sess.analyze_current(time_limit_ms=600)
    rows = res["ranked"]
    best = rows[0]
    assert best["rank"] == 1 and best["delta"] == 0 and best["tie"] is False
    assert best["pv"] and best["pv"][0]["action"] == best["action"]
    for step in best["pv"]:
        assert step["kind"] in ("play", "rune", "chance")
        if step["kind"] == "play":
            assert step["math"]["slot"] in (1, 2, 3) and step["math"]["card"]
    assert all(r["delta"] <= 1e-6 for r in rows) and all("exact" in r for r in rows)
    ties = [r for r in rows if r["tie"]]
    assert all(r["rank"] == 1 for r in ties)
    assert sum(1 for r in rows if r["pv"]) <= 5


def test_deep_search_keeps_lines_in_the_cache(tmp_path):
    sess = _session(tmp_path)
    sess.analyze_current(time_limit_ms=500)
    again = sess.cache.lookup(sess.state, sess.cfg, sess.current_objective())
    assert again is not None and again["ranked"][0]["pv"]


def test_apply_line_stops_when_input_is_needed(tmp_path):
    sess = _session(tmp_path)
    out = sess.apply_line(["PLAY A1", "RUNE HE"])               # Herald needs the offered runes
    assert out == {"played": 2, "phase": "awaiting_herald"}
    assert [e["event"] for e in sess.snapshot_dict()["turn_log"]] == ["PLAY A1", "RUNE HE"]
    assert sess.undo() is True and sess.undo() is True          # every step is its own undo entry


def test_apply_line_stops_at_the_end_of_the_turn(tmp_path):
    sess = _session(tmp_path, cards=("A1", "A1", "A1", "S2"), runes=("GL", "DI"))
    out = sess.apply_line(["PLAY A1", "PLAY A1", "PLAY A1", "PLAY S2"])   # the 4th step must not be attempted
    assert out["played"] == 3 and out["phase"] == "awaiting_turn_draw"


def test_candidate_previews_appear_with_two_cards_in_the_orbit(tmp_path):
    sess = _session(tmp_path, cards=("A1", "A1", "A1", "S2"), runes=("GL", "DI"))
    assert sess.snapshot_dict()["candidates"] == []
    sess.play_action("PLAY A1")
    assert sess.snapshot_dict()["candidates"] == []
    sess.play_action("PLAY A1")
    cands = {c["card"]: c for c in sess.snapshot_dict()["candidates"]}
    assert set(cands) == {"A1", "S2"}
    assert cands["A1"]["hits"] == 15 and cands["A1"]["forbidden"] is True
    assert cands["S2"]["hits"] == 3 and cands["S2"]["forbidden"] is False
    assert cands["A1"]["dmg"] > cands["S2"]["dmg"]
    # the preview must not have changed the game
    assert sess.snapshot_dict()["state"]["orbit"] == ["A1", "A1"]


def test_background_search_returns_lines_even_when_the_scout_solves_the_turn(tmp_path):
    """The 120 ms scout pass can solve a small position exactly, and then no deep search follows:
    its rows must carry the lines too (and the exact result is worth caching)."""
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    sess.new_combat(initial_em=3, has_e2=True, mode="hits", horizon_turns=1)
    sess.submit_turn_draw(["A2", "A3", "A3", "S5"], "GL", "DI")
    sess.start_background_analysis(time_limit_ms=2000)
    deadline = time.time() + 15
    while sess.snapshot_dict()["searching"] and time.time() < deadline:
        time.sleep(0.02)
    snap = sess.snapshot_dict()
    assert snap["searching"] is False and snap["last_error"] is None
    analysis = snap["analysis"]
    assert analysis["exact_turn_solved"] is True
    assert [s["action"] for s in analysis["ranked"][0]["pv"]] == ["PLAY A3", "PLAY A3", "RUNE GL", "PLAY A3"]
    cached = sess.cache.lookup(sess.state, sess.cfg, sess.current_objective())
    assert cached is not None and cached["ranked"][0]["pv"]


def test_deltas_follow_the_objective_score_not_the_damage(tmp_path):
    """The lines are ranked by the objective's score; 'Max hits' must not show a damage difference as the delta."""
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    sess.new_combat(initial_em=3, has_e2=True, mode="hits", horizon_turns=1)
    sess.submit_turn_draw(["A2", "A3", "A3", "S5"], "GL", "DI")
    rows = sess.analyze_current(time_limit_ms=2000)["ranked"]
    best = rows[0]
    assert [r["action"] for r in rows[:2]] == ["PLAY A3", "PLAY A2"] and len(rows) >= 3
    for r in rows:
        assert r["delta"] == pytest.approx(r["score"] - best["score"])
        assert r["delta_pct"] == pytest.approx(100.0 * (r["score"] - best["score"]) / best["score"])
        assert r["delta_dmg"] == pytest.approx(r["total_dmg"] - best["total_dmg"])
        assert r["delta"] <= 1e-9                                    # never "better than the best"
    assert -22.0 < rows[1]["delta_pct"] < -18.0                      # 12 hits instead of 15, whatever the damage says


def test_cache_rows_written_before_lines_existed_are_completed_on_lookup(tmp_path):
    """Rows cached by v0.2.5 and earlier (e.g. an overnight opening book) have neither lines nor ranks / deltas;
    the UI must still get complete rows."""
    cache = KnowledgeCache(tmp_path / "old.db")
    cfg = g.Config()
    s = g.create_initial_state(cfg)
    obj = make_objective("dmg")
    base = {"turn_dmg": 50.0, "turn_hits": 6.0, "total_hits": 30.0, "prob_15_hits": 0.0, "prob_12plus_hits": 0.0,
            "end_em": 1.0, "shield": 0.0, "atk_red": 0.0}
    old_rows = [dict(base, action="PLAY A1", score=100.0, total_dmg=100.0),
                dict(base, action="PLAY S2", score=80.0, total_dmg=80.0),
                dict(base, action="PLAY P3", score=99.95, total_dmg=99.95)]
    old_rows.sort(key=lambda r: -r["score"])
    with cache._connect() as con:
        con.execute("INSERT INTO cache (zobrist_hex, cfg_sig, turn, completed_pass, nodes_visited, ranked_json, engine_version)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (f"{s.zobrist_hash():016x}", config_signature(cfg, obj), 1, 2, 500, json.dumps(old_rows), 2))
    rows = cache.lookup(s, cfg, obj)["ranked"]
    assert [r["action"] for r in rows] == ["PLAY A1", "PLAY P3", "PLAY S2"]
    assert [r["rank"] for r in rows] == [1, 1, 3]                       # P3 is within 0.1 % of the best: a tie
    assert [r["tie"] for r in rows] == [False, True, False]
    assert rows[2]["delta"] == pytest.approx(-20.0) and rows[2]["delta_pct"] == pytest.approx(-20.0)
    assert rows[2]["delta_dmg"] == pytest.approx(-20.0)
    assert all(r["pv"] == [] and r["exact"] is False for r in rows)
