"""TX-1: manual input must be transactional.

A rejected manual draw / Alter outcome / session action must leave the game state,
the undo stack and the combat log exactly as they were.
"""
import json

import pytest

import gtulu as g
from gtulu.session import CombatSession


def _card_hist(codes):
    h = [0] * 15
    for c in codes:
        h[g.str_to_card(c)] += 1
    return h


def _fingerprint(s):
    return (
        list(s.draw_hist), list(s.discard_hist), list(s.hand_ast),
        list(s.hand_rune_5), list(s.hand_rune_0), s.orbit_len, list(s.orbit_cards),
        s.etched_memory, s.turn, s.asterisms_played_this_turn, s.e2_used_this_turn,
        s.stars_surge_stacks, s.tentacle_pips,
    )


def _boundary_state():
    """Draw pile holds only 2x A1, so any 4-card draw must reshuffle the discard pile."""
    s = g.create_initial_state(g.Config())
    draw = [0] * 15
    draw[g.str_to_card("A1")] = 2
    disc = [3] * 15
    disc[g.str_to_card("A1")] = 1          # 3 copies of A1 in total
    s.draw_hist = draw
    s.discard_hist = disc
    assert s.total_asterisms_conserved() == 45
    return s


def test_manual_draw_reshuffle_happy_path_still_works():
    s = _boundary_state()
    g.apply_manual_draw(s, [g.str_to_card(c) for c in ("A1", "A1", "S1", "S2")])
    assert list(s.hand_ast) == _card_hist(["A1", "A1", "S1", "S2"])
    assert s.total_discard() == 0                      # discard pile became the new draw pile
    assert s.total_draw() == 41
    assert s.total_asterisms_conserved() == 45


def test_manual_draw_failure_after_reshuffle_is_atomic():
    s = _boundary_state()
    before = _fingerprint(s)
    # Only ONE A1 is left in the discard pile, so the 4th requested card is impossible.
    with pytest.raises(RuntimeError):
        g.apply_manual_draw(s, [g.str_to_card("A1")] * 4)
    assert _fingerprint(s) == before


def test_manual_draw_missing_remaining_card_is_atomic():
    s = _boundary_state()
    before = _fingerprint(s)
    with pytest.raises(RuntimeError):                   # the 2 A1 left in the draw pile were not entered
        g.apply_manual_draw(s, [g.str_to_card(c) for c in ("S1", "S2", "S3", "S4")])
    assert _fingerprint(s) == before


def test_start_turn_manual_failure_leaves_turn_flags_alone():
    s = _boundary_state()
    s.asterisms_played_this_turn = 2
    s.e2_used_this_turn = True
    before = _fingerprint(s)
    with pytest.raises(RuntimeError):
        g.start_turn_manual(s, [g.str_to_card("A1")] * 4, g.Rune.Gleam, g.Rune.Dim)
    assert _fingerprint(s) == before


def test_alter_manual_rejects_cards_that_stay_in_their_set():
    s = g.create_initial_state(g.Config())
    g.apply_manual_draw(s, [g.str_to_card(c) for c in ("A1", "A1", "S2", "P3")])
    before = _fingerprint(s)
    # A1 -> A1 is impossible: Alter moves every card to a *different* Set.
    with pytest.raises(RuntimeError):
        g.apply_alter_manual(s, _card_hist(["A1", "S1", "A2", "P3"]).copy())
    assert _fingerprint(s) == before


def test_alter_manual_accepts_any_valid_outcome():
    s = g.create_initial_state(g.Config())
    g.apply_manual_draw(s, [g.str_to_card(c) for c in ("A1", "A1", "S2", "P3")])
    g.apply_alter_manual(s, _card_hist(["S1", "P1", "A2", "A3"]))   # A1->S1, A1->P1, S2->A2, P3->A3
    assert list(s.hand_ast) == _card_hist(["S1", "P1", "A2", "A3"])


def test_alter_manual_still_checks_brilliance_totals():
    s = g.create_initial_state(g.Config())
    g.apply_manual_draw(s, [g.str_to_card(c) for c in ("A1", "S2", "P3", "A4")])
    with pytest.raises(RuntimeError):
        g.apply_alter_manual(s, _card_hist(["S1", "P2", "A3", "A5"]))   # Brilliance multiset changed (4 -> 5)


def _session(tmp_path):
    sess = CombatSession(db_path=tmp_path / "c.db", model_path=tmp_path / "none.bin")
    sess.new_combat(initial_em=25, has_e2=True)
    return sess


def _snap_json(sess):
    return json.dumps(sess.snapshot_dict(), sort_keys=True)


def test_session_rejected_turn_draw_leaves_no_trace(tmp_path):
    sess = _session(tmp_path)
    draw = [0] * 15
    draw[g.str_to_card("A1")] = 2
    disc = [3] * 15
    disc[g.str_to_card("A1")] = 1
    sess.state.draw_hist = draw
    sess.state.discard_hist = disc
    before = _snap_json(sess)
    with pytest.raises(Exception):
        sess.submit_turn_draw(["A1", "A1", "A1", "A1"], "GL", "DI")
    assert _snap_json(sess) == before
    assert sess.snapshot_dict()["can_undo"] is False


def test_session_failed_rune_play_does_not_touch_undo_stack(tmp_path):
    sess = _session(tmp_path)
    sess.submit_turn_draw(["A1", "S2", "P3", "A4"], "HE", "BE")
    before = _snap_json(sess)
    undo_before = sess.snapshot_dict()["can_undo"]
    with pytest.raises(Exception):
        sess.play_action("RUNE GL")                    # no Gleam in hand
    assert _snap_json(sess) == before
    assert sess.snapshot_dict()["can_undo"] is undo_before
    assert sess.undo() is True                         # exactly one real step to undo (the draw)
    assert sess.undo() is False


def test_import_json_is_atomic_and_validated(tmp_path):
    sess = _session(tmp_path)
    sess.submit_turn_draw(["A1", "S2", "P3", "A4"], "HE", "BE")
    good = json.loads(sess.export_json())

    other = _session(tmp_path)
    other.new_combat(initial_em=40, has_e2=False)
    before = _snap_json(other)

    broken = json.loads(json.dumps(good))
    broken["state"]["draw_hist"] = broken["state"]["draw_hist"][:14]          # wrong length
    with pytest.raises(Exception):
        other.import_json(json.dumps(broken))
    assert _snap_json(other) == before

    lost_card = json.loads(json.dumps(good))
    lost_card["state"]["draw_hist"][0] -= 1                                    # only 44 cards in the deck
    with pytest.raises(ValueError):
        other.import_json(json.dumps(lost_card))
    assert _snap_json(other) == before

    other.import_json(json.dumps(good))                                         # a valid file still loads
    assert other.state.etched_memory == sess.state.etched_memory
