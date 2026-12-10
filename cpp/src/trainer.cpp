#include "trainer.hpp"
#include "win_throttle.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <exception>
#include <numeric>
#include <random>
#include <thread>
#include <tuple>

namespace gtulu {

namespace {

inline bool is_cancelled(std::atomic<bool>* cancel_flag) {
    return cancel_flag && cancel_flag->load(std::memory_order_relaxed);
}

Action pick_greedy_action(const GameState& s, const Config& cfg, const ObjectiveSpec& obj) {
    for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
        if (s.hand_rune_0[r] > 0 && r != static_cast<int>(Rune::Recast)) {
            return {ActionType::PlayRune0, static_cast<uint8_t>(r)};
        }
    }

    int best_c = -1;
    double best_score = -1e18;
    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        if (s.hand_ast[c] == 0) continue;
        GameState tmp = s;
        StepResult step = play_asterism(tmp, cfg, static_cast<uint8_t>(c));
        double sc = obj.w_dmg * step.total_dmg()
                  + obj.w_hits * static_cast<double>(step.stars_surge_hits)
                  + obj.w_shield * step.shield_gained
                  + obj.w_atk_red * step.enemy_atk_red;
        if (!step.turn_ended && s.orbit_len > 0) {
            uint8_t oc = s.orbit_cards[0];
            if (oc / 5 == c / 5) sc += 50.0 * obj.w_dmg + 0.5 * obj.w_hits;
            if (oc % 5 == c % 5) sc += 50.0 * obj.w_dmg + 0.5 * obj.w_hits;
        }
        if (best_c < 0 || sc > best_score) {
            best_score = sc;
            best_c = c;
        }
    }
    return {ActionType::PlayAsterism, static_cast<uint8_t>(std::max(0, best_c))};
}

void play_one_turn_with_solver(
    GameState& s,
    const Config& cfg,
    const ObjectiveSpec& obj,
    ExpectimaxSolver& solver,
    const SearchOptions& opts,
    std::mt19937_64& rng,
    SimGameStats& stats,
    const std::string& policy,
    std::atomic<bool>* cancel_flag
) {
    start_turn_rng(s, rng);
    int safety = 0;
    int herald_chains = 0;
    const uint8_t cur_turn = s.turn;
    std::array<uint8_t, 3> played_sets{};
    int orbit_idx = 0;

    while (s.turn == cur_turn && safety < 64) {
        if (is_cancelled(cancel_flag)) break;
        ++safety;
        Action act{};
        if (policy == "greedy") {
            act = pick_greedy_action(s, cfg, obj);
        } else {
            SearchOptions local_opts = opts;
            local_opts.seed = rng();
            auto res = solver.analyze(s, cfg, obj, local_opts, cancel_flag);
            if (res.cancelled || is_cancelled(cancel_flag) || res.ranked_actions.empty()) break;
            act = res.ranked_actions.front().action;
        }

        if (act.type == ActionType::PlayAsterism) {
            if (orbit_idx < 3) played_sets[orbit_idx++] = act.param / 5;
            StepResult step = play_asterism(s, cfg, act.param);
            stats.total_dmg += step.total_dmg();
            stats.total_shield += step.shield_gained;
            stats.total_atk_red += step.enemy_atk_red;
            stats.total_hits += step.stars_surge_hits;
            if (step.is_forbidden) ++stats.forbidden_count;

            if (step.turn_ended) {
                if (played_sets[0] == 0 && played_sets[1] == 0 && played_sets[2] == 0) ++stats.antares_turns;
                else if (played_sets[0] == 1 && played_sets[1] == 1 && played_sets[2] == 1) ++stats.scutum_turns;
                else if (played_sets[0] == 2 && played_sets[1] == 2 && played_sets[2] == 2) ++stats.pleiades_turns;
                else ++stats.mixed_turns;
            }
        } else {
            uint8_t tier = (act.type == ActionType::PlayRune0) ? 0 : 5;
            Rune r = static_cast<Rune>(act.param);
            if (r == Rune::Herald) {
                pay_rune(s, Rune::Herald, tier);
                auto h_opts = sample_3_distinct_runes(rng);
                if (policy == "greedy") {
                    apply_herald_choice(s, h_opts[0]);
                } else {
                    SearchOptions local_opts = opts;
                    local_opts.seed = rng();
                    auto ranked = solver.rank_herald_choices(s, h_opts, cfg, obj, local_opts, cancel_flag);
                    if (is_cancelled(cancel_flag) || ranked.empty()) break;
                    Rune pick = static_cast<Rune>(ranked.front().action.param);
                    if (pick == Rune::Herald && ++herald_chains > 8) {
                        for (const auto& cand : ranked) {
                            if (static_cast<Rune>(cand.action.param) != Rune::Herald) {
                                pick = static_cast<Rune>(cand.action.param);
                                break;
                            }
                        }
                    }
                    apply_herald_choice(s, pick);
                }
            } else {
                if (r == Rune::Recast) orbit_idx = 0;
                play_rune_rng(s, r, tier, rng, 0);
            }
        }
    }
}

} // namespace

SimCampaignResult simulate_games_batch(
    int num_games,
    const std::vector<Config>& configs,
    const ObjectiveSpec& obj,
    const SearchOptions& opts,
    const ValueNetEvaluator* evaluator,
    const std::string& policy,
    int num_threads,
    uint64_t seed,
    bool collect_snapshots,
    std::atomic<bool>* cancel_flag
) {
    set_process_priority(opts.process_priority);
    const auto t0 = std::chrono::steady_clock::now();

    SimCampaignResult out;
    if (num_games <= 0 || configs.empty()) return out;

    out.games.resize(static_cast<size_t>(num_games));
    int workers = std::clamp(num_threads, 1, std::max(1, num_games));
    std::vector<std::vector<BoundarySnapshot>> thread_snaps(static_cast<size_t>(workers));
    std::vector<std::exception_ptr> thread_errs(static_cast<size_t>(workers));

    auto worker_fn = [&](int tid) {
        try {
            ExpectimaxSolver solver(evaluator);
            SearchOptions local_opts = opts;
            local_opts.tt_log2_size = std::min(opts.tt_log2_size, 14);

            for (int g_idx = tid; g_idx < num_games; g_idx += workers) {
                if (is_cancelled(cancel_flag)) break;
                std::mt19937_64 rng(seed ^ (0x9E3779B97F4A7C15ULL * static_cast<uint64_t>(g_idx + 1)));
                const Config& cfg = configs[static_cast<size_t>(g_idx) % configs.size()];
                GameState s = create_initial_state(cfg);
                SimGameStats stats;

                for (int t = 1; t <= 6; ++t) {
                    if (is_cancelled(cancel_flag)) break;
                    if (collect_snapshots) {
                        thread_snaps[tid].push_back({s, cfg, obj});
                    }
                    play_one_turn_with_solver(s, cfg, obj, solver, local_opts, rng, stats, policy, cancel_flag);
                }
                stats.final_em = s.etched_memory;
                stats.final_stacks = s.stars_surge_stacks;
                stats.final_pips = s.tentacle_pips;
                out.games[g_idx] = stats;
            }
        } catch (...) {
            thread_errs[tid] = std::current_exception();
        }
    };

    if (workers == 1) {
        worker_fn(0);
    } else {
        std::vector<std::thread> pool;
        pool.reserve(static_cast<size_t>(workers));
        for (int w = 0; w < workers; ++w) pool.emplace_back(worker_fn, w);
        for (auto& th : pool) th.join();
    }

    for (auto& ep : thread_errs) {
        if (ep) std::rethrow_exception(ep);
    }

    if (collect_snapshots) {
        for (auto& v : thread_snaps) {
            out.snapshots.insert(out.snapshots.end(), v.begin(), v.end());
        }
    }

    const auto t1 = std::chrono::steady_clock::now();
    out.elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    return out;
}

std::vector<BellmanSample> generate_bellman_targets(
    const std::vector<BoundarySnapshot>& batch,
    int draws_per_state,
    const SearchOptions& opts,
    const ValueNetEvaluator* evaluator,
    int num_threads,
    uint64_t seed,
    std::atomic<bool>* cancel_flag
) {
    set_process_priority(opts.process_priority);
    std::vector<BellmanSample> samples(batch.size());
    if (batch.empty()) return samples;

    // Group indices by config/objective signature so workers reuse TT without clearing on every sample
    std::vector<size_t> order(batch.size());
    std::iota(order.begin(), order.end(), 0);
    std::sort(order.begin(), order.end(), [&](size_t ia, size_t ib) {
        const auto& a = batch[ia];
        const auto& b = batch[ib];
        return std::tie(a.cfg.atk, a.cfg.def_stat, a.cfg.init_base_tentacle_dmg,
                        a.cfg.tentacle_dmg_bonus_pct, a.cfg.has_e2, a.obj.horizon_turns, a.obj.w_hits) <
               std::tie(b.cfg.atk, b.cfg.def_stat, b.cfg.init_base_tentacle_dmg,
                        b.cfg.tentacle_dmg_bonus_pct, b.cfg.has_e2, b.obj.horizon_turns, b.obj.w_hits);
    });

    int k_draws = std::max(1, draws_per_state);
    int workers = std::clamp(num_threads, 1, static_cast<int>(batch.size()));
    std::vector<std::exception_ptr> thread_errs(static_cast<size_t>(workers));

    auto worker_fn = [&](int tid) {
        try {
            ExpectimaxSolver solver(evaluator);
            SearchOptions local_opts = opts;
            local_opts.tt_log2_size = std::min(opts.tt_log2_size, 14);

            const size_t n = order.size();
            const size_t begin = (n * static_cast<size_t>(tid)) / static_cast<size_t>(workers);
            const size_t end = (n * static_cast<size_t>(tid + 1)) / static_cast<size_t>(workers);

            for (size_t pos = begin; pos < end; ++pos) {
                if (is_cancelled(cancel_flag)) break;
                const size_t idx = order[pos];
                const auto& snap = batch[idx];
                std::mt19937_64 rng(seed ^ (0xBF58476D1CE4E5B9ULL * static_cast<uint64_t>(idx + 1)));

                double sum_dmg = 0.0;
                double sum_hits = 0.0;
                double sum_shield = 0.0;
                double sum_atk_red = 0.0;
                int completed_draws = 0;

                for (int k = 0; k < k_draws; ++k) {
                    if (is_cancelled(cancel_flag)) break;
                    GameState hand_state = snap.state;
                    start_turn_rng(hand_state, rng);
                    local_opts.seed = rng();
                    auto res = solver.analyze(hand_state, snap.cfg, snap.obj, local_opts, cancel_flag);
                    if (res.cancelled || is_cancelled(cancel_flag)) break;
                    if (!res.ranked_actions.empty()) {
                        const EvalVec& best = res.ranked_actions.front().eval;
                        sum_dmg += best.total_dmg;
                        sum_hits += best.total_hits;
                        sum_shield += best.shield;
                        sum_atk_red += best.atk_red;
                        ++completed_draws;
                    }
                }

                if (completed_draws == 0 || is_cancelled(cancel_flag)) break;

                double inv_k = 1.0 / static_cast<double>(completed_draws);
                double avg_dmg = sum_dmg * inv_k;
                double avg_hits = sum_hits * inv_k;
                double avg_shield = sum_shield * inv_k;
                double avg_atk_red = sum_atk_red * inv_k;

                BoundaryFeatures bf = extract_boundary_features(snap.state, snap.cfg, snap.obj);
                const EvalVec& base = bf.analytical_base;
                const int max_t = std::clamp(static_cast<int>(snap.obj.horizon_turns), 1, 6);
                double rem = static_cast<double>(std::max(1, (max_t + 1) - static_cast<int>(snap.state.turn)));

                BellmanSample out;
                out.features = bf.x;
                double ratio = std::max(0.2, avg_dmg / std::max(1.0, base.total_dmg));
                out.targets[0] = static_cast<float>(std::clamp(std::log(ratio), -1.5, 1.5));
                out.targets[1] = static_cast<float>(std::clamp((avg_hits - base.total_hits) / rem, -6.0, 6.0));
                out.targets[2] = static_cast<float>((avg_shield - base.shield) / std::max(1.0, snap.cfg.def_stat));
                out.targets[3] = static_cast<float>((avg_atk_red - base.atk_red) / std::max(1.0, snap.cfg.def_stat));
                out.true_total_dmg = avg_dmg;
                out.true_total_hits = avg_hits;
                samples[idx] = out;
            }
        } catch (...) {
            thread_errs[tid] = std::current_exception();
        }
    };

    if (workers == 1) {
        worker_fn(0);
    } else {
        std::vector<std::thread> pool;
        pool.reserve(static_cast<size_t>(workers));
        for (int w = 0; w < workers; ++w) pool.emplace_back(worker_fn, w);
        for (auto& th : pool) th.join();
    }

    for (auto& ep : thread_errs) {
        if (ep) std::rethrow_exception(ep);
    }

    return samples;
}

} // namespace gtulu