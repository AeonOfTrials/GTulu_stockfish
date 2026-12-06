"""What the UI relies on from the session: errors are reported, versions change when (and only when) they should."""
import time

import gtulu as g
from gtulu.session import CombatSession


def _ready_session(tmp_path):
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    sess.new_combat(initial_em=25, has_e2=True)
    sess.submit_turn_draw(["A1", "S2", "P3", "A4"], "HE", "BE")
    return sess


def _wait_idle(sess, timeout=5.0):
    deadline = time.time() + timeout
    while sess.snapshot_dict()["searching"] and time.time() < deadline:
        time.sleep(0.02)
    assert sess.snapshot_dict()["searching"] is False


def test_solver_failure_is_reported_not_swallowed(tmp_path):
    sess = _ready_session(tmp_path)

    class Boom:
        def analyze(self, *_a, **_k):
            raise RuntimeError("boom")

    sess.solver = Boom()
    sess.start_background_analysis(time_limit_ms=300)
    _wait_idle(sess)
    snap = sess.snapshot_dict()
    assert "boom" in snap["last_error"]

    sess.solver = g.ExpectimaxSolver()               # a later successful search clears the error
    sess.start_background_analysis(time_limit_ms=200)
    _wait_idle(sess)
    snap = sess.snapshot_dict()
    assert snap["last_error"] is None and snap["analysis"] is not None


def test_versions_track_board_and_ranking_changes(tmp_path):
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    first = sess.snapshot_dict()
    assert sess.snapshot_dict()["state_version"] == first["state_version"]        # reading changes nothing

    sess.new_combat(initial_em=25, has_e2=True)
    v1 = sess.snapshot_dict()["state_version"]
    assert v1 > first["state_version"]

    sess.submit_turn_draw(["A1", "S2", "P3", "A4"], "HE", "BE")
    v2 = sess.snapshot_dict()["state_version"]
    assert v2 > v1

    ranking_before = sess.snapshot_dict()["analysis_version"]
    sess.start_background_analysis(time_limit_ms=200)
    _wait_idle(sess)
    snap = sess.snapshot_dict()
    assert snap["state_version"] == v2                    # a search never touches the board ...
    assert snap["analysis_version"] > ranking_before      # ... but it does change the ranking
    assert snap["analysis"]["ranked"]

    sess.play_action("PLAY A1")
    v3 = sess.snapshot_dict()["state_version"]
    assert v3 > v2
    assert sess.undo() is True
    assert sess.snapshot_dict()["state_version"] > v3

    exported = sess.export_json()
    before_import = sess.snapshot_dict()["state_version"]
    sess.import_json(exported)
    assert sess.snapshot_dict()["state_version"] > before_import
