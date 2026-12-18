"""ENG-PV: principal variations and per-step math from the engine."""
import random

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


def _line(ae):
    return [st.action.to_string() for st in ae.pv]


def _analyze(state, cfg, obj, ms=2000, **kw):
    opts = g.SearchOptions()
    opts.time_limit_ms = ms
    opts.want_pv = True
    for k, v in kw.items():
        setattr(opts, k, v)
    return g.ExpectimaxSolver().analyze(state, cfg, obj, opts)


def test_pv_of_the_orbit_split_with_e2():
    cfg = g.Config()
    cfg.initial_etched_memory = 3
    cfg.has_e2 = True
    s = g.create_initial_state(cfg)
    _setup(s, ["A2", "A3", "A3", "S5"], rune5=[g.Rune.Gleam])
    obj = g.ObjectiveSpec.max_hits()
    obj.single_turn_only = True

    best = _analyze(s, cfg, obj).ranked_actions[0]
    assert _line(best) == ["PLAY A3", "PLAY A3", "RUNE GL", "PLAY A3"]
    gleam = best.pv[2]
    assert gleam.effective_cost == 3 and gleam.e2_discount is True           # E2 armed by the two Asterisms
    last = best.pv[-1]
    assert last.ends_turn and last.has_breakdown
    bd = last.breakdown
    assert bd.stars_surge and bd.hits == 15 and bd.brilliance_kind == 2 and bd.set_kind == 2
    assert (bd.base_hits, bd.brilliance_bonus, bd.set_bonus) == (3, 6, 6)
    assert [g.card_to_str(c) for c in bd.orbit_cards] == ["A3", "A3", "A3"]
    assert last.em_after == 0 and last.aftershock == 0


def test_pv_stops_at_a_random_outcome():
    cfg = g.Config()
    cfg.initial_etched_memory = 5
    s = g.create_initial_state(cfg)
    _setup(s, ["A2", "A3", "A3", "S5"], rune5=[g.Rune.Herald])
    obj = g.ObjectiveSpec.max_hits()
    obj.single_turn_only = True

    res = _analyze(s, cfg, obj)
    herald = next(x for x in res.ranked_actions if x.action.to_string() == "RUNE HE")
    assert [st.chance for st in herald.pv] == [True]                          # Herald's result is random: the line ends
    assert herald.pv[0].effective_cost == 5 and herald.pv[0].em_after == 0


def test_breakdown_reproduces_worked_example_a():
    cfg = g.Config()
    s = g.create_initial_state(cfg)
    _setup(s, ["A1", "S2", "P3", "A4"])

    r1, b1 = g.play_asterism_explained(s, cfg, g.str_to_card("A1"))
    assert (b1.slot, b1.orbit_mv, b1.stars_surge) == (1, 9.40, False)
    assert b1.orbit_dmg == pytest.approx(1823.6) and r1.orbit_dmg == pytest.approx(b1.orbit_dmg)

    r2, b2 = g.play_asterism_explained(s, cfg, g.str_to_card("S2"))
    assert b2.orbit_dmg == pytest.approx(2793.6) and b2.orbit_atk_red == pytest.approx(38.88)

    r3, b3 = g.play_asterism_explained(s, cfg, g.str_to_card("P3"))
    assert b3.orbit_pips == 9 and b3.orbit_dmg == pytest.approx(2793.6)
    assert b3.stars_surge and b3.hits == 9
    assert (b3.n_antares, b3.n_scutum, b3.n_pleiades) == (1, 1, 1)
    assert (b3.brilliance_kind, b3.brilliance_bonus, b3.set_kind, b3.set_bonus) == (1, 3, 1, 3)
    assert b3.base_mv == pytest.approx(11.2) and b3.eff_atk == pytest.approx(194.0)
    assert b3.ss_dmg == pytest.approx(19555.2) and r3.stars_surge_dmg == pytest.approx(b3.ss_dmg)
    assert list(b3.hit_dmg[:9]) == pytest.approx([2172.8] * 9) and b3.hit_dmg[9] == 0.0
    assert b3.ss_atk_red == pytest.approx(58.32) and b3.ss_pips == 9
    assert (b3.buff_before, b3.buff_after) == (0.0, 0.0)


def test_pleiades_pursuit_reports_the_growing_buff_per_hit():
    cfg = g.Config()
    s = g.create_initial_state(cfg)
    _setup(s, ["P5", "P5", "P5", "A1"])
    g.play_asterism(s, cfg, g.str_to_card("P5"))
    g.play_asterism(s, cfg, g.str_to_card("P5"))
    _, bd = g.play_asterism_explained(s, cfg, g.str_to_card("P5"))
    assert bd.hits == 15 and bd.buff_before == 0.0 and bd.buff_after == pytest.approx(0.30)
    assert bd.hit_mv[0] == pytest.approx(9.60 * 1.02) and bd.hit_mv[14] == pytest.approx(9.60 * 1.30)
    assert bd.ss_dmg == pytest.approx(32405.76)


def test_explained_play_is_identical_to_the_plain_play():
    rng = random.Random(7)
    cfg = g.Config()
    cfg.init_base_tentacle_dmg = 40.0
    cfg.tentacle_dmg_bonus_pct = 0.5
    for seed in range(60):
        base = g.create_initial_state(cfg)
        g.start_turn_rng(base, 1000 + seed)
        a, b = base.copy(), base.copy()
        while True:
            cards = [c for c in range(15) if a.hand_ast[c] > 0]
            c = rng.choice(cards)
            ra = g.play_asterism(a, cfg, c)
            rb, bd = g.play_asterism_explained(b, cfg, c)
            assert (ra.orbit_dmg, ra.stars_surge_dmg, ra.enemy_atk_red, ra.shield_gained, ra.stars_surge_hits, ra.turn_ended) == \
                   (rb.orbit_dmg, rb.stars_surge_dmg, rb.enemy_atk_red, rb.shield_gained, rb.stars_surge_hits, rb.turn_ended)
            assert a == b
            assert bd.card == c and bd.stars_surge == ra.turn_ended
            if ra.turn_ended:
                assert bd.hits == ra.stars_surge_hits and bd.ss_dmg == pytest.approx(ra.stars_surge_dmg)
                break


def test_pv_is_off_by_default():
    cfg = g.Config()
    s = g.create_initial_state(cfg)
    _setup(s, ["A1", "A1", "A1", "S2"])
    opts = g.SearchOptions()
    opts.time_limit_ms = 200
    res = g.ExpectimaxSolver().analyze(s, cfg, g.ObjectiveSpec.max_dmg(1), opts)
    assert all(len(x.pv) == 0 for x in res.ranked_actions)


@pytest.mark.parametrize("seed", [11, 12, 13])
def test_pv_lines_replay_on_a_copy_of_the_position(seed):
    cfg = g.Config()
    cfg.initial_etched_memory = 25
    cfg.has_e2 = True
    s = g.create_initial_state(cfg)
    g.start_turn_rng(s, seed)
    res = _analyze(s, cfg, g.ObjectiveSpec.max_dmg(3), ms=400)
    assert res.ranked_actions
    with_pv = [x for x in res.ranked_actions if x.pv]
    assert 1 <= len(with_pv) <= 5
    for ae in with_pv:
        line = ae.pv
        assert line[0].action.to_string() == ae.action.to_string()
        assert all(not st.chance for st in line[:-1]) and all(not st.ends_turn for st in line[:-1])
        t = s.copy()
        for st in line:
            a = st.action
            if a.type == g.ActionType.PlayAsterism:
                g.play_asterism(t, cfg, a.param)
            elif not st.chance:
                tier = 0 if a.type == g.ActionType.PlayRune0 else 5
                g.pay_rune(t, g.Rune(a.param), tier)
                (g.apply_gleam if g.Rune(a.param) == g.Rune.Gleam else g.apply_dim)(t)
            assert st.em_after == t.etched_memory or st.chance
        if line[-1].ends_turn:
            assert t.turn == s.turn + 1
