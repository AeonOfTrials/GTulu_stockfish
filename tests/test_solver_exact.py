import pytest
import gtulu as g


def _setup(state, ast_codes, rune5=(), rune0=()):
    g.apply_manual_draw(state, [g.str_to_card(c) for c in ast_codes])
    r5 = list(state.hand_rune_5)
    for r in rune5:
        r5[int(r)] += 1
    state.hand_rune_5 = r5
    r0 = list(state.hand_rune_0)
    for r in rune0:
        r0[int(r)] += 1
    state.hand_rune_0 = r0


def test_solver_discovers_orbit_split_with_e2():
    """
    Hand: [A2, A3, A3, S5] + Gleam(5), EM=3, E2=True.
    Gleam cannot be played first (costs 5 > 3).
    Solver MUST discover: Play A3 -> Play A3 (E2 arms!) -> Play Gleam(3) (A2->A3) -> Play A3 => 15 hits!
    """
    cfg = g.Config()
    cfg.initial_etched_memory = 3
    cfg.has_e2 = True
    s = g.create_initial_state(cfg)
    _setup(s, ["A2", "A3", "A3", "S5"], rune5=[g.Rune.Gleam])

    solver = g.ExpectimaxSolver()
    obj = g.ObjectiveSpec.max_hits()
    obj.single_turn_only = True
    opts = g.SearchOptions()
    opts.time_limit_ms = 2000

    res = solver.analyze(s, cfg, obj, opts)
    assert res.exact_turn_solved is True
    best = res.ranked_actions[0]
    assert best.action.to_string() == "PLAY A3"
    assert best.eval.turn_hits == pytest.approx(15.0)
    assert best.eval.prob_15_hits == pytest.approx(1.0)


def test_solver_herald_fixed_point_chaining():
    """
    Hand: [A2, A3, A3, S5] + Herald(5), EM=5, E2=False.
    Both Gleam (via A3->A3->Gleam->A3) and Dim (via A2->A2->Dim->A2) guarantee 15 hits!
    Exact Herald chaining hits ~87.2% (25/29 base + Beckon topdeck fallback),
    strictly higher than single-roll ~74%.
    """
    cfg = g.Config()
    cfg.initial_etched_memory = 5
    s = g.create_initial_state(cfg)
    _setup(s, ["A2", "A3", "A3", "S5"], rune5=[g.Rune.Herald])

    solver = g.ExpectimaxSolver()
    obj = g.ObjectiveSpec.max_hits()
    obj.single_turn_only = True
    opts = g.SearchOptions()
    opts.time_limit_ms = 2000

    res = solver.analyze(s, cfg, obj, opts)
    assert res.completed_pass >= 2
    herald_eval = next(x for x in res.ranked_actions if x.action.to_string() == "RUNE HE")
    assert 0.855 <= herald_eval.eval.prob_15_hits <= 0.885

def test_solver_multi_turn_switches_pleiades_turn1_to_antares_turn6():
    """
    Hand has both 3x A1 and 3x P1, Base Tentacle=0, EM=0.
    On Turn 1 (5 future turns left), solver must pick P1 to scale Buff + Tentacles.
    On Turn 6 (last turn), solver must pick A1 for immediate burst DMG.
    """
    cfg = g.Config()
    cfg.init_base_tentacle_dmg = 0.0
    solver = g.ExpectimaxSolver()
    obj = g.ObjectiveSpec.max_dmg()
    opts = g.SearchOptions()
    opts.time_limit_ms = 1000

    # Turn 1
    s1 = g.create_initial_state(cfg)
    s1.turn = 1
    _setup(s1, ["A1", "A1", "A1", "P1", "P1", "P1"])
    r1 = solver.analyze(s1, cfg, obj, opts)
    assert r1.ranked_actions[0].action.to_string() == "PLAY P1"

    # Turn 6
    s6 = g.create_initial_state(cfg)
    s6.turn = 6
    _setup(s6, ["A1", "A1", "A1", "P1", "P1", "P1"])
    r6 = solver.analyze(s6, cfg, obj, opts)
    assert r6.ranked_actions[0].action.to_string() == "PLAY A1"
    assert r6.ranked_actions[0].eval.turn_dmg == pytest.approx(52845.6)


def test_solver_alter_and_beckon_full_turn():
    """Smoke test verifying Alter + Beckon + Recast solve fast within budget."""
    cfg = g.Config()
    cfg.initial_etched_memory = 15
    cfg.has_e2 = True
    s = g.create_initial_state(cfg)
    _setup(s, ["A1", "S3", "P4", "S5"], rune5=[g.Rune.Beckon, g.Rune.Recast])

    solver = g.ExpectimaxSolver()
    obj = g.ObjectiveSpec.max_dmg()
    opts = g.SearchOptions()
    opts.time_limit_ms = 1500
    opts.recast_root_samples = 32

    res = solver.analyze(s, cfg, obj, opts)
    assert len(res.ranked_actions) > 0
    assert res.completed_pass >= 1
    assert res.nodes_visited > 0

def test_solver_never_plays_recast_before_orbit_asterisms():
    """
    With 4 Asterisms in hand, empty Orbit, Recast available, and E2=True:
    playing 2 Asterisms into Orbit before Recast strictly dominates immediate Recast
    (identical post-Recast deck, free 1x+2x Orbit damage, AND arms E2 -2 EM discount).
    """
    cfg = g.Config()
    cfg.initial_etched_memory = 15
    cfg.has_e2 = True
    s = g.create_initial_state(cfg)
    _setup(s, ["A1", "S2", "P3", "A4"], rune5=[g.Rune.Recast])

    solver = g.ExpectimaxSolver()
    opts = g.SearchOptions()
    opts.time_limit_ms = 1500

    for obj in (g.ObjectiveSpec.max_dmg(6), g.ObjectiveSpec.max_hits(6)):
        res = solver.analyze(s, cfg, obj, opts)
        best = res.ranked_actions[0].action.to_string()
        assert best != "RUNE RE"
        assert best.startswith("PLAY ")