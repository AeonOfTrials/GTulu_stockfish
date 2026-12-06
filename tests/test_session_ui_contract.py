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


def test_fresh_session_starts_from_the_shared_defaults(tmp_path):
    from gtulu.config import DEFAULT_COMBAT

    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    snap = sess.snapshot_dict()
    assert snap["cfg"]["initial_etched_memory"] == DEFAULT_COMBAT["initial_em"] == 25
    assert snap["cfg"]["has_e2"] is DEFAULT_COMBAT["has_e2"] is True
    assert snap["horizon_turns"] == DEFAULT_COMBAT["horizon_turns"] and snap["mode"] == DEFAULT_COMBAT["mode"]
    assert snap["time_limit_ms"] == DEFAULT_COMBAT["time_limit_ms"]

    other = CombatSession(db_path=tmp_path / "cache2.db", model_path=tmp_path / "none.bin")
    other.new_combat(initial_em=40, has_e2=False)
    other.new_combat()                                     # no arguments == the same defaults as a fresh session
    assert other.snapshot_dict()["cfg"] == snap["cfg"]
    assert other.snapshot_dict()["state"]["etched_memory"] == 25


def test_api_new_without_a_body_uses_the_shared_defaults(tmp_path):
    import json
    import threading
    import urllib.request

    from gtulu.config import PresetStore
    from gtulu.web_ui import create_server

    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    sess.new_combat(initial_em=40, has_e2=False)
    srv = create_server("127.0.0.1", 0, session=sess, presets=PresetStore(tmp_path / "p.json"),
                        bg_dir=tmp_path, icons_dir=tmp_path)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/new", data=b"{}",
                                     headers={"Content-Type": "application/json"}, method="POST")
        assert json.loads(urllib.request.urlopen(req).read())["ok"] is True
    finally:
        srv.shutdown()
        srv.server_close()
    cfg = sess.snapshot_dict()["cfg"]
    assert cfg["initial_etched_memory"] == 25 and cfg["has_e2"] is True


def test_solver_is_never_used_by_two_threads_at_once(tmp_path):
    """ENG-2: ExpectimaxSolver (and its transposition table) is not thread-safe; stop_background_search()
    only waits 1 s for a search to wind down, so a search that ignores the cancel flag used to overlap the next call."""
    import threading
    from types import SimpleNamespace

    sess = _ready_session(tmp_path)

    class Probe:
        def __init__(self):
            self.active = 0
            self.max_active = 0
            self.mu = threading.Lock()

        def _run(self):
            with self.mu:
                self.active += 1
                self.max_active = max(self.max_active, self.active)
            time.sleep(1.3)                                # ignores cancel: outlives the 1 s join
            with self.mu:
                self.active -= 1

        def analyze(self, *_a, **_k):
            self._run()
            return SimpleNamespace(ranked_actions=[], completed_pass=1, exact_turn_solved=True, cancelled=False,
                                   nodes_visited=0, tt_hits=0, elapsed_ms=0.0)

        def rank_herald_choices(self, *_a, **_k):
            self._run()
            return []

    probe = Probe()
    sess.solver = probe
    sess.start_background_analysis(time_limit_ms=200)
    time.sleep(0.2)
    sess.analyze_current(time_limit_ms=200)                # must wait for the first search instead of overlapping it
    _wait_idle(sess, timeout=8.0)
    assert probe.max_active == 1
