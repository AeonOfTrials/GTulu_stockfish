import statistics
import time
import gtulu as g
from gtulu.config import KnowledgeCache, make_objective
from gtulu.offline_trainer import run_backward_training


def test_value_net_zero_init_matches_analytical(tmp_path):
    cfg = g.Config()
    cfg.initial_etched_memory = 30
    cfg.has_e2 = True
    s = g.create_initial_state(cfg)
    s.turn = 3
    s.stars_surge_stacks = 12
    s.tentacle_pips = 45

    obj = make_objective("dmg")
    bf = g.extract_boundary_features(s, cfg, obj)
    assert len(bf.x) == 32

    vn = g.ValueNetEvaluator()
    net = g.TinyMLP()
    vn.set_turn_net(3, net)
    v_vn = vn.evaluate_boundary(s, cfg, obj)
    assert v_vn.total_dmg == bf.analytical_base.total_dmg
    assert v_vn.total_hits == bf.analytical_base.total_hits

    bin_path = tmp_path / "vn_test.bin"
    assert vn.save_binary(str(bin_path)) is True
    vn2 = g.ValueNetEvaluator()
    assert vn2.load_binary(str(bin_path)) is True
    assert vn2.has_turn_net(3) is True
    assert vn2.has_turn_net(4) is False
    v_vn2 = vn2.evaluate_boundary(s, cfg, obj)
    assert v_vn2.total_dmg == v_vn.total_dmg


def test_backward_training_and_simulator_smoke(tmp_path):
    t0 = time.perf_counter()
    model_path = tmp_path / "model.bin"
    vn = run_backward_training(
        games_for_snapshots=8,
        samples_per_turn=16,
        draws_per_state=2,
        sim_time_ms=40,
        bell_time_ms=50,
        threads=2,
        output_model=model_path,
        ckpt_dir=tmp_path,
        seed=101,
        verbose=True,
    )
    for t in range(1, 7):
        assert vn.has_turn_net(t) is True

    cfg = g.Config()
    cfg.initial_etched_memory = 25
    cfg.has_e2 = True
    obj = make_objective("dmg")
    opts = g.SearchOptions()
    opts.max_pass = 1
    opts.time_limit_ms = 50

    t_sim = time.perf_counter()
    greedy = g.simulate_games_batch(10, [cfg], obj, opts, None, "greedy", 2, 7, False)
    trained = g.simulate_games_batch(10, [cfg], obj, opts, vn, "solver", 2, 7, False)

    mean_greedy = statistics.mean(x.total_dmg for x in greedy.games)
    mean_trained = statistics.mean(x.total_dmg for x in trained.games)
    print(
        f"[TestSummary] train+eval={time.perf_counter() - t0:.2f}s (bench={time.perf_counter() - t_sim:.2f}s) | "
        f"greedy={mean_greedy:,.0f} vs trained={mean_trained:,.0f}",
        flush=True,
    )
    assert mean_trained > mean_greedy * 1.25


def test_knowledge_cache_roundtrip(tmp_path):
    cfg = g.Config()
    cfg.initial_etched_memory = 20
    s = g.create_initial_state(cfg)
    g.start_turn_rng(s, 55)

    obj = make_objective("dmg")
    opts = g.SearchOptions()
    opts.max_pass = 1
    opts.time_limit_ms = 50
    solver = g.ExpectimaxSolver()
    res = solver.analyze(s, cfg, obj, opts)

    cache = KnowledgeCache(tmp_path / "test_cache.db")
    assert cache.lookup(s, cfg, obj) is None
    cache.store(s, cfg, obj, res)
    hit = cache.lookup(s, cfg, obj)
    assert hit is not None
    assert hit["ranked"][0]["action"] == res.ranked_actions[0].action.to_string()