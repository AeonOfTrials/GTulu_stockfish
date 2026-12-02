import pytest
import gtulu as g


def _setup_manual_hand(state, ast_codes, rune5_list=(), rune0_list=()):
    """Helper for exact worked-example testing without RNG."""
    cards = [g.str_to_card(c) for c in ast_codes]
    g.apply_manual_draw(state, cards)
    r5 = list(state.hand_rune_5)
    for r in rune5_list:
        r5[int(r)] += 1
    state.hand_rune_5 = r5
    r0 = list(state.hand_rune_0)
    for r in rune0_list:
        r0[int(r)] += 1
    state.hand_rune_0 = r0


def test_example_a_mixed_consecutive():
    cfg = g.Config()
    cfg.initial_etched_memory = 20
    s = g.create_initial_state(cfg)

    _setup_manual_hand(
        s,
        ["A1", "S2", "P3", "A4"],
        rune5_list=[g.Rune.Gleam, g.Rune.Dim],
    )

    r1 = g.play_asterism(s, cfg, g.str_to_card("A1"))
    assert r1.orbit_dmg == pytest.approx(1823.6)

    r2 = g.play_asterism(s, cfg, g.str_to_card("S2"))
    assert r2.orbit_dmg == pytest.approx(2793.6)
    assert r2.enemy_atk_red == pytest.approx(38.88)

    r3 = g.play_asterism(s, cfg, g.str_to_card("P3"))
    assert r3.orbit_dmg == pytest.approx(2793.6)
    assert r3.stars_surge_hits == 9
    assert r3.stars_surge_dmg == pytest.approx(19555.2)
    assert r3.enemy_atk_red == pytest.approx(58.32)
    assert r3.turn_ended is True

    total_turn_dmg = r1.total_dmg() + r2.total_dmg() + r3.total_dmg()
    assert total_turn_dmg == pytest.approx(26966.0)
    assert r2.enemy_atk_red + r3.enemy_atk_red == pytest.approx(97.2)
    # 9 pips from Slot 3 Pleiades + 9 pips from 9 Stars Surge hits = 18 pips = 19.44 Tentacle DMG
    assert s.tentacle_pips == 18
    assert 0.01 * cfg.def_stat * s.tentacle_pips == pytest.approx(19.44)
    # 2 unplayed runes discarded -> Aftershock +2 EM
    assert s.etched_memory == 22
    assert s.turn == 2
    assert s.total_asterisms_conserved() == 45


def test_example_b_3_pleiades_forbidden():
    cfg = g.Config()
    s = g.create_initial_state(cfg)
    _setup_manual_hand(s, ["P5", "P5", "P5", "A1"])

    r1 = g.play_asterism(s, cfg, g.str_to_card("P5"))
    r2 = g.play_asterism(s, cfg, g.str_to_card("P5"))
    r3 = g.play_asterism(s, cfg, g.str_to_card("P5"))

    assert r3.stars_surge_hits == 15
    assert r3.is_forbidden is True
    assert r1.orbit_dmg + r2.orbit_dmg + r3.orbit_dmg == pytest.approx(5587.2)
    assert r3.stars_surge_dmg == pytest.approx(32405.76)
    assert r1.total_dmg() + r2.total_dmg() + r3.total_dmg() == pytest.approx(37992.96)
    assert s.stars_surge_stacks == 15  # +30%
    assert s.tentacle_pips == 63       # +68.04
    assert 0.01 * cfg.def_stat * s.tentacle_pips == pytest.approx(68.04)


def test_example_c_3_antares_tentacle_scaling():
    cfg = g.Config()
    cfg.init_base_tentacle_dmg = 100.0
    cfg.tentacle_dmg_bonus_pct = 0.50
    s = g.create_initial_state(cfg)
    s.stars_surge_stacks = 15  # +30% carried from Example B

    _setup_manual_hand(s, ["A1", "A1", "A1", "S1"])
    r1 = g.play_asterism(s, cfg, g.str_to_card("A1"))
    r2 = g.play_asterism(s, cfg, g.str_to_card("A1"))
    r3 = g.play_asterism(s, cfg, g.str_to_card("A1"))

    assert r3.stars_surge_hits == 15
    assert r1.orbit_dmg + r2.orbit_dmg + r3.orbit_dmg == pytest.approx(10941.6)
    assert r3.stars_surge_dmg == pytest.approx(180835.2)
    assert r1.total_dmg() + r2.total_dmg() + r3.total_dmg() == pytest.approx(191776.8)


def test_example_d_e2_herald_0cost_waiting():
    cfg = g.Config()
    cfg.initial_etched_memory = 20
    cfg.has_e2 = True
    s = g.create_initial_state(cfg)

    _setup_manual_hand(s, ["A1", "S2", "P4", "A3"], rune5_list=[g.Rune.Herald, g.Rune.Gleam])

    # 1. Play Herald (-5 -> 15), discover Alter (cost 0)
    g.pay_rune(s, g.Rune.Herald, 5)
    g.apply_herald_choice(s, g.Rune.Alter)
    assert s.etched_memory == 15

    # 2. Play 2 Asterisms -> E2 armed
    g.play_asterism(s, cfg, g.str_to_card("A1"))
    g.play_asterism(s, cfg, g.str_to_card("S2"))
    assert s.asterisms_played_this_turn == 2
    assert s.e2_used_this_turn is False

    # 3. Play 0-cost Alter -> E2 waits!
    assert g.get_effective_rune_cost(s, g.Rune.Alter, 0) == 0
    g.pay_rune(s, g.Rune.Alter, 0)
    assert s.etched_memory == 15
    assert s.e2_used_this_turn is False

    # 4. Play 5-cost Gleam -> E2 discounts 5 -> 3 and consumes
    assert g.get_effective_rune_cost(s, g.Rune.Gleam, 5) == 3
    g.pay_rune(s, g.Rune.Gleam, 5)
    g.apply_gleam(s)
    assert s.etched_memory == 12
    assert s.e2_used_this_turn is True

    # 5. Play 3rd Asterism (P4 was shifted by Gleam to P5!)
    r3 = g.play_asterism(s, cfg, g.str_to_card("P5"))
    assert r3.turn_ended is True
    assert s.etched_memory == 12


def test_recast_discards_orbit_and_aftershock():
    cfg = g.Config()
    cfg.initial_etched_memory = 15
    cfg.has_e2 = True
    s = g.create_initial_state(cfg)

    g.start_turn_manual(
        s,
        [g.str_to_card("A1"), g.str_to_card("S2"), g.str_to_card("P3"), g.str_to_card("A4")],
        g.Rune.Recast,
        g.Rune.Expand,
    )
    g.play_asterism(s, cfg, g.str_to_card("A1"))
    g.play_asterism(s, cfg, g.str_to_card("S2"))
    assert s.orbit_len == 2

    # Play Recast with E2 discount (5 -> 3 -> 12 EM left), then Expand triggers +1 Aftershock -> 13 EM
    g.pay_rune(s, g.Rune.Recast, 5)
    aftershock = g.clear_for_recast_before_refill(s)
    assert aftershock == 1
    assert s.etched_memory == 13
    assert s.orbit_len == 0
    assert s.total_discard() == 4  # 2 from Orbit + 2 from Hand
    assert s.total_asterisms_conserved() == 45

    g.apply_recast_manual(
        s,
        [g.str_to_card("P1"), g.str_to_card("P2"), g.str_to_card("P3"), g.str_to_card("P4")],
        g.Rune.Gleam,
        g.Rune.Dim,
    )
    assert s.total_asterisms_conserved() == 45


def test_mirror_cap_and_circular_gleam_dim():
    cfg_no_mirror = g.Config()
    cfg_no_mirror.initial_etched_memory = 49
    s1 = g.create_initial_state(cfg_no_mirror)
    assert s1.max_etched_memory == 50
    g.gain_etched_memory(s1, 5)
    assert s1.etched_memory == 50

    cfg_auto_mirror = g.Config()
    cfg_auto_mirror.initial_etched_memory = 55
    s2 = g.create_initial_state(cfg_auto_mirror)
    assert s2.max_etched_memory == 65
    g.gain_etched_memory(s2, 20)
    assert s2.etched_memory == 65

    # Circular V -> I -> V
    _setup_manual_hand(s2, ["A5", "S1", "P1", "P2"])
    g.apply_gleam(s2)
    assert s2.hand_ast[g.str_to_card("A1")] == 1
    assert s2.hand_ast[g.str_to_card("S2")] == 1
    g.apply_dim(s2)
    assert s2.hand_ast[g.str_to_card("A5")] == 1
    assert s2.hand_ast[g.str_to_card("S1")] == 1