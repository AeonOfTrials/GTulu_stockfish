"""ENG-PV on the Python side: rows carry their lines, ties and deltas; lines can be applied; previews for the 3rd card."""
import time

import pytest

import gtulu as g
from gtulu.config import KnowledgeCache, make_objective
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
