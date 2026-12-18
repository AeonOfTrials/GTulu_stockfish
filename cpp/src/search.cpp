#include "search.hpp"
#include "win_throttle.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <stdexcept>

namespace gtulu {

namespace {

constexpr uint64_t hash_combine(uint64_t a, uint64_t b) {
    a ^= b + 0x9e3779b97f4a7c15ULL + (a << 6) + (a >> 2);
    return a;
}

uint64_t compute_config_sig(const Config& cfg, const ObjectiveSpec& obj) {
    uint64_t h = 0x123456789ABCDEF0ULL;
    auto mix_double = [&](double d) {
        uint64_t bits = 0;
        std::memcpy(&bits, &d, sizeof(bits));
        h = hash_combine(h, bits);
    };
    mix_double(cfg.atk);
    mix_double(cfg.def_stat);
    mix_double(cfg.init_base_tentacle_dmg);
    mix_double(cfg.tentacle_dmg_bonus_pct);
    h = hash_combine(h, static_cast<uint64_t>(cfg.has_e2));
    h = hash_combine(h, static_cast<uint64_t>(cfg.resolved_max_em()));
    mix_double(obj.w_dmg);
    mix_double(obj.w_hits);
    mix_double(obj.w_shield);
    mix_double(obj.w_atk_red);
    h = hash_combine(h, static_cast<uint64_t>(obj.horizon_turns));
    h = hash_combine(h, static_cast<uint64_t>(obj.single_turn_only));
    mix_double(obj.single_turn_em_bonus);
    return h;
}

GameState canonicalize_for_tt(const GameState& s) {
    GameState c = s;
    if (!c.has_e2 || c.e2_used_this_turn) {
        c.asterisms_played_this_turn = 0;
    } else if (c.asterisms_played_this_turn > 2) {
        c.asterisms_played_this_turn = 2;
    }
    return c;
}

// Playing Asterisms never grants EM; only Recast (already affordable) can grant Aftershock EM.
bool any_rune_possible_this_turn(const GameState& s) {
    for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
        if (s.hand_rune_0[r] > 0) return true;
    }
    const uint8_t min_cost = (s.has_e2 && !s.e2_used_this_turn) ? 3 : 5;
    if (s.etched_memory >= min_cost) {
        for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
            if (s.hand_rune_5[r] > 0) return true;
        }
    }
    return false;
}

uint8_t effective_recast_tag(const GameState& s, int recast_rem) {
    bool has_recast = (s.hand_rune_0[static_cast<int>(Rune::Recast)] > 0) ||
                      (s.hand_rune_5[static_cast<int>(Rune::Recast)] > 0 && s.etched_memory >= 3);
    if (!has_recast && s.etched_memory < 3 && s.total_hand_runes() == 0) {
        return 255;
    }
    return static_cast<uint8_t>(std::clamp(recast_rem, 0, 10));
}

// Taper strictly by RNG steps (stoch_depth), NEVER by deterministic PlayAsterism/Gleam depth!
int taper_cap(int base_cap, int stoch_depth, int max_stoch_depth) {
    if (stoch_depth >= max_stoch_depth) return 1;
    if (stoch_depth <= 0) return base_cap;
    if (stoch_depth == 1) return std::max(4, base_cap / 2);
    if (stoch_depth == 2) return std::max(2, base_cap / 4);
    return std::max(1, base_cap / 8);
}

struct PrecomputedTriples {
    std::array<std::array<uint8_t, 3>, 35> triples{};
    PrecomputedTriples() {
        int idx = 0;
        for (uint8_t a = 0; a < 7; ++a) {
            for (uint8_t b = a + 1; b < 7; ++b) {
                for (uint8_t c = b + 1; c < 7; ++c) {
                    triples[idx++] = {a, b, c};
                }
            }
        }
    }
};

const PrecomputedTriples& all_rune_triples() {
    static const PrecomputedTriples t;
    return t;
}

double binom(int n, int k) {
    static constexpr double fact[21] = {
        1, 1, 2, 6, 24, 120, 720, 5040, 40320, 362880, 3628800,
        39916800, 479001600, 6227020800.0, 87178291200.0, 1307674368000.0,
        20922789888000.0, 355687428096000.0, 6402373705728000.0,
        121645100408832000.0, 2432902008176640000.0
    };
    if (k < 0 || k > n || n > 20) return 0.0;
    return fact[n] / (fact[k] * fact[n - k]);
}

struct AlterOutcome {
    std::array<uint8_t, NUM_CARD_TYPES> hand_ast{};
    double prob = 0.0;
};

void build_alter_recursive(
    const std::vector<std::pair<uint8_t, uint8_t>>& nonzero,
    size_t idx,
    std::array<uint8_t, NUM_CARD_TYPES>& cur,
    double cur_prob,
    std::vector<AlterOutcome>& out
) {
    if (idx == nonzero.size()) {
        for (auto& ex : out) {
            if (ex.hand_ast == cur) {
                ex.prob += cur_prob;
                return;
            }
        }
        out.push_back({cur, cur_prob});
        return;
    }

    uint8_t cid = nonzero[idx].first;
    uint8_t cnt = nonzero[idx].second;
    int st = cid / 5;
    int br = cid % 5;
    int s1 = (st + 1) % 3;
    int s2 = (st + 2) % 3;
    double inv2k = std::ldexp(1.0, -static_cast<int>(cnt));

    for (int j = 0; j <= static_cast<int>(cnt); ++j) {
        double p = cur_prob * binom(cnt, j) * inv2k;
        cur[s1 * 5 + br] += static_cast<uint8_t>(j);
        cur[s2 * 5 + br] += static_cast<uint8_t>(cnt - j);
        build_alter_recursive(nonzero, idx + 1, cur, p, out);
        cur[s1 * 5 + br] -= static_cast<uint8_t>(j);
        cur[s2 * 5 + br] -= static_cast<uint8_t>(cnt - j);
    }
}

EvalVec fast_rollout_after_action(
    GameState s,
    const Action& first_act,
    const Config& cfg,
    const ObjectiveSpec& obj,
    const TurnBoundaryEvaluator* evaluator,
    std::mt19937_64& rng
) {
    EvalVec total{};
    const uint8_t cur_turn = s.turn;

    if (first_act.type == ActionType::PlayAsterism) {
        StepResult sr = play_asterism(s, cfg, first_act.param);
        total.add_step(sr, obj);
        if (sr.turn_ended) {
            EvalVec fut = evaluator->evaluate_boundary(s, cfg, obj);
            total.score += fut.score;
            total.total_dmg += fut.total_dmg;
            total.total_hits += fut.total_hits;
            total.shield += fut.shield;
            total.atk_red += fut.atk_red;
            total.end_em = fut.end_em;
            return total;
        }
    } else {
        uint8_t tier = (first_act.type == ActionType::PlayRune0) ? 0 : 5;
        play_rune_rng(s, static_cast<Rune>(first_act.param), tier, rng, 0);
    }

    for (int step = 0; step < 16 && s.turn == cur_turn; ++step) {
        if (s.orbit_len >= 3) break;
        bool played_free = false;
        for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
            if (r == static_cast<int>(Rune::Recast) || r == static_cast<int>(Rune::Herald)) continue;
            if (s.hand_rune_0[r] > 0) {
                play_rune_rng(s, static_cast<Rune>(r), 0, rng, 0);
                played_free = true;
                break;
            }
        }
        if (played_free) continue;

        int best_c = -1;
        double best_sc = -1e18;
        for (int c = 0; c < NUM_CARD_TYPES; ++c) {
            if (s.hand_ast[c] == 0) continue;
            GameState tmp = s;
            StepResult sr = play_asterism(tmp, cfg, static_cast<uint8_t>(c));
            double sc = obj.w_dmg * sr.total_dmg() + obj.w_hits * static_cast<double>(sr.stars_surge_hits);
            if (!sr.turn_ended && s.orbit_len > 0) {
                uint8_t oc = s.orbit_cards[0];
                if (oc / 5 == c / 5) sc += 50.0 * obj.w_dmg + 0.5 * obj.w_hits;
                if (oc % 5 == c % 5) sc += 50.0 * obj.w_dmg + 0.5 * obj.w_hits;
            }
            if (best_c < 0 || sc > best_sc) {
                best_sc = sc;
                best_c = c;
            }
        }
        if (best_c < 0) break;
        StepResult sr = play_asterism(s, cfg, static_cast<uint8_t>(best_c));
        total.add_step(sr, obj);
        if (sr.turn_ended) {
            EvalVec fut = evaluator->evaluate_boundary(s, cfg, obj);
            total.score += fut.score;
            total.total_dmg += fut.total_dmg;
            total.total_hits += fut.total_hits;
            total.shield += fut.shield;
            total.atk_red += fut.atk_red;
            total.end_em = fut.end_em;
            break;
        }
    }
    return total;
}

} // namespace

std::string Action::to_string() const {
    if (type == ActionType::PlayAsterism) {
        return "PLAY " + card_to_str(param);
    }
    if (type == ActionType::PlayRune5) {
        return "RUNE " + rune_to_str(static_cast<Rune>(param));
    }
    return "RUNE " + rune_to_str(static_cast<Rune>(param)) + "(0)";
}

ExpectimaxSolver::ExpectimaxSolver(const TurnBoundaryEvaluator* evaluator)
    : evaluator_(evaluator ? evaluator : &default_eval_) {}

void ExpectimaxSolver::set_evaluator(const TurnBoundaryEvaluator* evaluator) {
    evaluator_ = evaluator ? evaluator : &default_eval_;
    clear_tt();
}

void ExpectimaxSolver::clear_tt() {
    std::fill(tt_.begin(), tt_.end(), TTEntry{});
}

void ExpectimaxSolver::ensure_tt(int log2_size, uint64_t sig) {
    int clamped = std::clamp(log2_size, 10, 22);
    size_t sz = static_cast<size_t>(1ULL) << clamped;
    if (tt_.size() != sz) {
        tt_.assign(sz, TTEntry{});
        tt_mask_ = sz - 1;
        tt_sig_ = sig;
    } else if (tt_sig_ != sig) {
        clear_tt();
        tt_sig_ = sig;
    }
}

bool ExpectimaxSolver::tt_lookup(
    const GameState& s,
    uint64_t h,
    uint8_t req_quality,
    uint8_t rem_tag,
    EvalVec& out,
    bool& exact_out
) {
    const TTEntry& e = tt_[h & tt_mask_];
    if (e.valid && e.hash == h && e.quality >= req_quality &&
        (e.recast_rem_tag == rem_tag || e.recast_rem_tag == 255) &&
        e.state == s) {
        out = e.eval;
        exact_out = (e.quality == 255);
        return true;
    }
    return false;
}

void ExpectimaxSolver::tt_store(
    const GameState& s,
    uint64_t h,
    const EvalVec& val,
    uint8_t quality,
    uint8_t rem_tag,
    const Action* best
) {
    TTEntry& e = tt_[h & tt_mask_];
    if (!e.valid || e.hash != h || quality >= e.quality) {
        e.hash = h;
        e.state = s;
        e.eval = val;
        e.quality = quality;
        e.recast_rem_tag = rem_tag;
        e.valid = true;
        e.has_best = (best != nullptr);
        if (best) e.best_action = *best;
    }
}

bool ExpectimaxSolver::tt_best_action(const GameState& s, uint64_t h, Action& out) const {
    const TTEntry& e = tt_[h & tt_mask_];
    if (e.valid && e.hash == h && e.has_best && e.state == s) {
        out = e.best_action;
        return true;
    }
    return false;
}


ExpectimaxSolver::ActionList ExpectimaxSolver::legal_actions(
    const GameState& s,
    int recast_rem,
    int depth,
    int shift_streak
) const {
    ActionList acts;
    if (s.orbit_len >= 3 || s.turn > 6) return acts;

    const bool prune_recast = (depth >= 1) && (s.orbit_len < 2) &&
                              (s.total_hand_asterisms() >= static_cast<uint32_t>(2 - s.orbit_len));
    const bool prune_gleam = (shift_streak < 0) || (shift_streak >= 4);
    const bool prune_dim = (shift_streak > 0) || (shift_streak <= -4);

    for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
        if (r == static_cast<int>(Rune::Recast) && (recast_rem <= 0 || prune_recast)) continue;
        if (r == static_cast<int>(Rune::Gleam) && prune_gleam) continue;
        if (r == static_cast<int>(Rune::Dim) && prune_dim) continue;
        if (s.hand_rune_0[r] > 0) {
            acts.push({ActionType::PlayRune0, static_cast<uint8_t>(r)});
        }
    }
    for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
        if (r == static_cast<int>(Rune::Recast) && (recast_rem <= 0 || prune_recast)) continue;
        if (r == static_cast<int>(Rune::Gleam) && prune_gleam) continue;
        if (r == static_cast<int>(Rune::Dim) && prune_dim) continue;
        if (s.hand_rune_5[r] > 0) {
            uint8_t cost = get_effective_rune_cost(s, static_cast<Rune>(r), 5);
            if (s.etched_memory >= cost) {
                acts.push({ActionType::PlayRune5, static_cast<uint8_t>(r)});
            }
        }
    }
    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        if (s.hand_ast[c] > 0) {
            acts.push({ActionType::PlayAsterism, static_cast<uint8_t>(c)});
        }
    }
    return acts;
}

ExpectimaxSolver::NodeResult ExpectimaxSolver::solve_deterministic_asterisms(
    const GameState& s,
    const Config& cfg,
    const ObjectiveSpec& obj,
    SearchContext& ctx,
    Action* best_out
) const {
    const uint32_t need = 3u - static_cast<uint32_t>(s.orbit_len);
    if (s.total_hand_asterisms() < need) {
        EvalVec penalty;
        penalty.score = -1e18;
        return {penalty, true};
    }

    EvalVec best{};
    bool first = true;

    if (need == 1u) {
        for (int c1 = 0; c1 < NUM_CARD_TYPES; ++c1) {
            if (s.hand_ast[c1] == 0) continue;
            GameState s1 = s;
            StepResult st1 = play_asterism(s1, cfg, static_cast<uint8_t>(c1));
            EvalVec ev = evaluator_->evaluate_boundary(s1, cfg, obj);
            ev.add_step(st1, obj);
            if (first || ev.score > best.score) {
                best = ev;
                if (best_out) *best_out = Action{ActionType::PlayAsterism, static_cast<uint8_t>(c1)};
                first = false;
            }
        }
        return {best, true};
    }

    if (need == 2u) {
        for (int c1 = 0; c1 < NUM_CARD_TYPES; ++c1) {
            if (s.hand_ast[c1] == 0) continue;
            GameState s1 = s;
            StepResult st1 = play_asterism(s1, cfg, static_cast<uint8_t>(c1));
            for (int c2 = 0; c2 < NUM_CARD_TYPES; ++c2) {
                if (s1.hand_ast[c2] == 0) continue;
                GameState s2 = s1;
                StepResult st2 = play_asterism(s2, cfg, static_cast<uint8_t>(c2));
                EvalVec ev = evaluator_->evaluate_boundary(s2, cfg, obj);
                ev.add_step(st2, obj);
                ev.add_step(st1, obj);
                if (first || ev.score > best.score) {
                    best = ev;
                    if (best_out) *best_out = Action{ActionType::PlayAsterism, static_cast<uint8_t>(c1)};
                    first = false;
                }
            }
        }
        return {best, true};
    }

    // need == 3 (orbit_len == 0)
    for (int c1 = 0; c1 < NUM_CARD_TYPES; ++c1) {
        if (s.hand_ast[c1] == 0) continue;
        GameState s1 = s;
        StepResult st1 = play_asterism(s1, cfg, static_cast<uint8_t>(c1));
        for (int c2 = 0; c2 < NUM_CARD_TYPES; ++c2) {
            if (s1.hand_ast[c2] == 0) continue;
            GameState s2 = s1;
            StepResult st2 = play_asterism(s2, cfg, static_cast<uint8_t>(c2));
            for (int c3 = 0; c3 < NUM_CARD_TYPES; ++c3) {
                if (s2.hand_ast[c3] == 0) continue;
                ++ctx.nodes;
                if (ctx.should_abort()) return {};
                GameState s3 = s2;
                StepResult st3 = play_asterism(s3, cfg, static_cast<uint8_t>(c3));
                EvalVec ev = evaluator_->evaluate_boundary(s3, cfg, obj);
                ev.add_step(st3, obj);
                ev.add_step(st2, obj);
                ev.add_step(st1, obj);
                if (first || ev.score > best.score) {
                    best = ev;
                    if (best_out) *best_out = Action{ActionType::PlayAsterism, static_cast<uint8_t>(c1)};
                    first = false;
                }
            }
        }
    }
    return {best, true};
}

ExpectimaxSolver::NodeResult ExpectimaxSolver::eval_herald_fixed_point(
    const GameState& s_after_pay,
    const Config& cfg,
    const ObjectiveSpec& obj,
    const PassBudget& budget,
    int depth,
    int stoch_depth,
    int recast_rem,
    int shift_streak,
    bool allow_delayed_herald,
    SearchContext& ctx
) {
    if (stoch_depth >= budget.max_stoch_depth) {
        auto t = sample_3_distinct_runes(ctx.rng);
        GameState ch = s_after_pay;
        apply_herald_choice(ch, t[0]);
        auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, shift_streak, ctx);
        res.is_exact = false;
        return res;
    }

    std::array<EvalVec, NUM_RUNE_TYPES> child_eval{};
    bool all_exact = true;

    for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
        if (r == static_cast<int>(Rune::Herald)) continue;
        GameState next = s_after_pay;
        apply_herald_choice(next, static_cast<Rune>(r));
        auto res = search_node(next, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, shift_streak, ctx);
        if (ctx.aborted) return {};
        child_eval[r] = res.eval;
        all_exact &= res.is_exact;
    }

    const auto& triples = all_rune_triples().triples;

    if (allow_delayed_herald && (stoch_depth + 1 < budget.max_stoch_depth)) {
        GameState next_h = s_after_pay;
        apply_herald_choice(next_h, Rune::Herald);
        auto res_h = search_node(next_h, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, shift_streak, ctx);
        if (ctx.aborted) return {};
        child_eval[static_cast<int>(Rune::Herald)] = res_h.eval;
        all_exact &= res_h.is_exact;

        EvalVec sum{};
        constexpr double w = 1.0 / 35.0;
        for (const auto& t : triples) {
            const EvalVec* best = &child_eval[t[0]];
            if (child_eval[t[1]].score > best->score) best = &child_eval[t[1]];
            if (child_eval[t[2]].score > best->score) best = &child_eval[t[2]];
            sum.add_weighted(*best, w);
        }
        return {sum, all_exact};
    }

    EvalVec v_h = child_eval[0];
    for (int r = 1; r < NUM_RUNE_TYPES; ++r) {
        if (r == static_cast<int>(Rune::Herald)) continue;
        if (child_eval[r].score > v_h.score) v_h = child_eval[r];
    }

    constexpr int H_IDX = static_cast<int>(Rune::Herald);
    constexpr double w = 1.0 / 35.0;
    for (int iter = 0; iter < 16; ++iter) {
        EvalVec next_vh{};
        for (const auto& t : triples) {
            const EvalVec& e0 = (t[0] == H_IDX) ? v_h : child_eval[t[0]];
            const EvalVec& e1 = (t[1] == H_IDX) ? v_h : child_eval[t[1]];
            const EvalVec& e2 = (t[2] == H_IDX) ? v_h : child_eval[t[2]];
            const EvalVec* best = &e0;
            if (e1.score > best->score) best = &e1;
            if (e2.score > best->score) best = &e2;
            next_vh.add_weighted(*best, w);
        }
        v_h = next_vh;
    }

    return {v_h, all_exact};
}

ExpectimaxSolver::NodeResult ExpectimaxSolver::eval_action(
    const GameState& s,
    const Action& act,
    const Config& cfg,
    const ObjectiveSpec& obj,
    const PassBudget& budget,
    int depth,
    int stoch_depth,
    int recast_rem,
    int shift_streak,
    SearchContext& ctx
) {
    if (ctx.should_abort()) return {};

    if (act.type == ActionType::PlayAsterism) {
        GameState next = s;
        StepResult step = play_asterism(next, cfg, act.param);
        if (step.turn_ended) {
            EvalVec ev = evaluator_->evaluate_boundary(next, cfg, obj);
            ev.add_step(step, obj);
            return {ev, true};
        }
        auto child = search_node(next, cfg, obj, budget, depth + 1, stoch_depth, recast_rem, 0, ctx);
        if (ctx.aborted) return {};
        child.eval.add_step(step, obj);
        return child;
    }

    const uint8_t cost_tier = (act.type == ActionType::PlayRune0) ? 0 : 5;
    const Rune r = static_cast<Rune>(act.param);
    GameState paid = s;
    pay_rune(paid, r, cost_tier);

    switch (r) {
        case Rune::Gleam:
            apply_gleam(paid);
            return search_node(paid, cfg, obj, budget, depth + 1, stoch_depth, recast_rem, shift_streak + 1, ctx);

        case Rune::Dim:
            apply_dim(paid);
            return search_node(paid, cfg, obj, budget, depth + 1, stoch_depth, recast_rem, shift_streak - 1, ctx);

        case Rune::Alter: {
            int acap = taper_cap(budget.alter_cap, stoch_depth, budget.max_stoch_depth);
            if (acap <= 1) {
                GameState ch = paid;
                apply_alter_rng(ch, ctx.rng);
                auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, 0, ctx);
                res.is_exact = false;
                return res;
            }
            std::vector<std::pair<uint8_t, uint8_t>> nonzero;
            uint64_t est_combos = 1;
            for (int c = 0; c < NUM_CARD_TYPES; ++c) {
                if (paid.hand_ast[c] > 0) {
                    nonzero.emplace_back(static_cast<uint8_t>(c), paid.hand_ast[c]);
                    est_combos *= static_cast<uint64_t>(paid.hand_ast[c] + 1);
                    if (est_combos > 100000ULL) break;
                }
            }
            if (est_combos <= static_cast<uint64_t>(acap)) {
                std::vector<AlterOutcome> outcomes;
                std::array<uint8_t, NUM_CARD_TYPES> buf{};
                build_alter_recursive(nonzero, 0, buf, 1.0, outcomes);
                EvalVec sum{};
                bool exact = true;
                for (const auto& o : outcomes) {
                    GameState ch = paid;
                    ch.hand_ast = o.hand_ast;
                    auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, 0, ctx);
                    if (ctx.aborted) return {};
                    sum.add_weighted(res.eval, o.prob);
                    exact &= res.is_exact;
                }
                return {sum, exact};
            } else {
                EvalVec sum{};
                double w = 1.0 / static_cast<double>(acap);
                for (int i = 0; i < acap; ++i) {
                    GameState ch = paid;
                    apply_alter_rng(ch, ctx.rng);
                    auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, 0, ctx);
                    if (ctx.aborted) return {};
                    sum.add_weighted(res.eval, w);
                }
                return {sum, false};
            }
        }

        case Rune::Herald: {
            bool allow_delay = (cost_tier == 5);
            return eval_herald_fixed_point(paid, cfg, obj, budget, depth, stoch_depth, recast_rem, shift_streak, allow_delay, ctx);
        }

        case Rune::Beckon: {
            int bcap = taper_cap(budget.beckon_cap, stoch_depth, budget.max_stoch_depth);
            if (bcap <= 1) {
                GameState ch = paid;
                draw_asterisms(ch, 2, ctx.rng);
                auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, 0, ctx);
                res.is_exact = false;
                return res;
            }
            uint32_t d_rem = paid.total_draw();
            if (d_rem == 0) {
                paid.draw_hist = paid.discard_hist;
                paid.discard_hist.fill(0);
                d_rem = paid.total_draw();
            }

            struct PairOutcome { uint8_t c1; uint8_t c2; double p; };
            std::vector<PairOutcome> outcomes;

            if (d_rem == 1) {
                uint8_t first_c = 0;
                for (int c = 0; c < NUM_CARD_TYPES; ++c) {
                    if (paid.draw_hist[c] == 1) { first_c = static_cast<uint8_t>(c); break; }
                }
                --paid.draw_hist[first_c];
                ++paid.hand_ast[first_c];
                paid.draw_hist = paid.discard_hist;
                paid.discard_hist.fill(0);
                uint32_t new_d = paid.total_draw();
                if (new_d == 0) {
                    return search_node(paid, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, 0, ctx);
                }
                EvalVec sum{};
                bool exact = true;
                for (int c = 0; c < NUM_CARD_TYPES; ++c) {
                    if (paid.draw_hist[c] == 0) continue;
                    double p = static_cast<double>(paid.draw_hist[c]) / static_cast<double>(new_d);
                    GameState ch = paid;
                    --ch.draw_hist[c];
                    ++ch.hand_ast[c];
                    auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, 0, ctx);
                    if (ctx.aborted) return {};
                    sum.add_weighted(res.eval, p);
                    exact &= res.is_exact;
                }
                return {sum, exact};
            }

            if (d_rem >= 2) {
                double denom = static_cast<double>(d_rem) * static_cast<double>(d_rem - 1);
                for (int c1 = 0; c1 < NUM_CARD_TYPES; ++c1) {
                    uint8_t n1 = paid.draw_hist[c1];
                    if (n1 == 0) continue;
                    if (n1 >= 2) {
                        double p = static_cast<double>(n1) * static_cast<double>(n1 - 1) / denom;
                        outcomes.push_back({static_cast<uint8_t>(c1), static_cast<uint8_t>(c1), p});
                    }
                    for (int c2 = c1 + 1; c2 < NUM_CARD_TYPES; ++c2) {
                        uint8_t n2 = paid.draw_hist[c2];
                        if (n2 == 0) continue;
                        double p = 2.0 * static_cast<double>(n1) * static_cast<double>(n2) / denom;
                        outcomes.push_back({static_cast<uint8_t>(c1), static_cast<uint8_t>(c2), p});
                    }
                }
            }

            if (outcomes.empty()) {
                return search_node(paid, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, 0, ctx);
            }

            if (static_cast<int>(outcomes.size()) <= bcap) {
                EvalVec sum{};
                bool exact = true;
                for (const auto& o : outcomes) {
                    GameState ch = paid;
                    --ch.draw_hist[o.c1];
                    ++ch.hand_ast[o.c1];
                    --ch.draw_hist[o.c2];
                    ++ch.hand_ast[o.c2];
                    auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, 0, ctx);
                    if (ctx.aborted) return {};
                    sum.add_weighted(res.eval, o.p);
                    exact &= res.is_exact;
                }
                return {sum, exact};
            } else {
                EvalVec sum{};
                double w = 1.0 / static_cast<double>(bcap);
                for (int i = 0; i < bcap; ++i) {
                    GameState ch = paid;
                    draw_asterisms(ch, 2, ctx.rng);
                    auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, 0, ctx);
                    if (ctx.aborted) return {};
                    sum.add_weighted(res.eval, w);
                }
                return {sum, false};
            }
        }

        case Rune::Expand: {
            int ecap = taper_cap(budget.expand_cap, stoch_depth, budget.max_stoch_depth);
            if (ecap <= 1) {
                auto t = sample_3_distinct_runes(ctx.rng);
                GameState ch = paid;
                ++ch.hand_rune_5[static_cast<uint8_t>(t[0])];
                ++ch.hand_rune_5[static_cast<uint8_t>(t[1])];
                ++ch.hand_rune_5[static_cast<uint8_t>(t[2])];
                auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, shift_streak, ctx);
                res.is_exact = false;
                return res;
            }
            const auto& triples = all_rune_triples().triples;
            if (ecap >= 35) {
                EvalVec sum{};
                bool exact = true;
                constexpr double w = 1.0 / 35.0;
                for (const auto& t : triples) {
                    GameState ch = paid;
                    ++ch.hand_rune_5[t[0]];
                    ++ch.hand_rune_5[t[1]];
                    ++ch.hand_rune_5[t[2]];
                    auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, shift_streak, ctx);
                    if (ctx.aborted) return {};
                    sum.add_weighted(res.eval, w);
                    exact &= res.is_exact;
                }
                return {sum, exact};
            } else {
                EvalVec sum{};
                double w = 1.0 / static_cast<double>(ecap);
                for (int i = 0; i < ecap; ++i) {
                    auto t = sample_3_distinct_runes(ctx.rng);
                    GameState ch = paid;
                    ++ch.hand_rune_5[static_cast<uint8_t>(t[0])];
                    ++ch.hand_rune_5[static_cast<uint8_t>(t[1])];
                    ++ch.hand_rune_5[static_cast<uint8_t>(t[2])];
                    auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem, shift_streak, ctx);
                    if (ctx.aborted) return {};
                    sum.add_weighted(res.eval, w);
                }
                return {sum, false};
            }
        }

        case Rune::Recast: {
            clear_for_recast_before_refill(paid);
            const bool at_stoch_root = (stoch_depth == 0);
            int samples = at_stoch_root
                ? budget.recast_root_samples
                : taper_cap(budget.recast_deep_samples, stoch_depth, budget.max_stoch_depth);
            samples = std::max(1, samples);

            // Common Random Numbers (CRN) when stoch_depth==0 so immediate RE and PLAY->PLAY->RE
            // evaluate the exact same N refill outcomes without Monte Carlo ranking inversions!
            std::mt19937_64 crn_rng(
                ctx.base_seed ^ (0x9E3779B97F4A7C15ULL * static_cast<uint64_t>(budget.quality + 1))
            );
            std::mt19937_64& r_src = at_stoch_root ? crn_rng : ctx.rng;

            EvalVec sum{};
            double w = 1.0 / static_cast<double>(samples);
            for (int i = 0; i < samples; ++i) {
                GameState ch = paid;
                draw_asterisms(ch, 4, r_src);
                auto r2 = sample_2_distinct_runes(r_src);
                ++ch.hand_rune_5[static_cast<uint8_t>(r2[0])];
                ++ch.hand_rune_5[static_cast<uint8_t>(r2[1])];
                auto res = search_node(ch, cfg, obj, budget, depth + 1, stoch_depth + 1, recast_rem - 1, 0, ctx);
                if (ctx.aborted) return {};
                sum.add_weighted(res.eval, w);
            }
            return {sum, false};
        }
    }
    throw std::logic_error("Unhandled Rune type");
}

ExpectimaxSolver::NodeResult ExpectimaxSolver::search_node(
    const GameState& s,
    const Config& cfg,
    const ObjectiveSpec& obj,
    const PassBudget& budget,
    int depth,
    int stoch_depth,
    int recast_rem,
    int shift_streak,
    SearchContext& ctx
) {
    ++ctx.nodes;
    if (ctx.should_abort()) return {};

    if (s.turn > obj.horizon_turns || s.turn > 6) {
        return {EvalVec{}, true};
    }

    GameState cs = canonicalize_for_tt(s);
    uint64_t h = zobrist().hash(cs);
    uint8_t rtag = effective_recast_tag(cs, recast_rem);
    EvalVec cached;
    bool cached_exact = false;
    if (tt_lookup(cs, h, budget.quality, rtag, cached, cached_exact)) {
        ++ctx.tt_hits;
        return {cached, cached_exact};
    }

    // Fast path: once no Rune can ever become playable this turn, solve remaining 1..3 Asterisms in-place
    if (s.orbit_len < 3 && !any_rune_possible_this_turn(s)) {
        Action det_a{};
        auto det = solve_deterministic_asterisms(s, cfg, obj, ctx, &det_a);
        if (ctx.aborted) return {};
        const bool det_ok = det.eval.score > -1e17;     // -1e18 marks "not enough Asterisms in hand"
        tt_store(cs, h, det.eval, 255, 255, det_ok ? &det_a : nullptr);
        return det;
    }

    ActionList acts = legal_actions(s, recast_rem, depth, shift_streak);
    if (acts.count == 0) {
        EvalVec penalty;
        penalty.score = -1e18;
        return {penalty, true};
    }

    EvalVec best{};
    Action best_a{};
    bool first = true;
    bool all_children_exact = true;

    for (int i = 0; i < acts.count; ++i) {
        auto res = eval_action(s, acts.items[i], cfg, obj, budget, depth, stoch_depth, recast_rem, shift_streak, ctx);
        if (ctx.aborted) return {};
        all_children_exact &= res.is_exact;
        if (first || res.eval.score > best.score) {
            best = res.eval;
            best_a = acts.items[i];
            first = false;
        }
    }

    uint8_t q = all_children_exact ? 255 : budget.quality;
    tt_store(cs, h, best, q, rtag, &best_a);
    return {best, all_children_exact};
}

std::vector<PVStep> ExpectimaxSolver::extract_pv(
    const GameState& root,
    const Action& first,
    const Config& cfg,
    const ObjectiveSpec& obj,
    const PassBudget& budget,
    int max_len,
    SearchContext& ctx
) {
    std::vector<PVStep> pv;
    GameState s = root;
    Action act = first;
    const int recast_rem = budget.max_recast_depth;
    int shift_streak = 0;

    for (int i = 0; i < max_len; ++i) {
        PVStep step;
        step.action = act;

        if (act.type == ActionType::PlayAsterism) {
            if (act.param >= NUM_CARD_TYPES || s.hand_ast[act.param] == 0 || s.orbit_len >= 3) break;
            const uint8_t em_before = s.etched_memory;
            step.runes_left = static_cast<uint8_t>(s.orbit_len == 2 ? s.total_hand_runes() : 0);
            StepBreakdown bd;
            StepResult sr = play_asterism(s, cfg, act.param, &bd);
            step.has_breakdown = true;
            step.breakdown = bd;
            step.ends_turn = sr.turn_ended;
            step.aftershock = static_cast<uint8_t>(s.etched_memory > em_before ? s.etched_memory - em_before : 0);
            shift_streak = 0;
        } else {
            const uint8_t tier = (act.type == ActionType::PlayRune0) ? 0 : 5;
            const Rune r = static_cast<Rune>(act.param);
            const uint8_t cost = get_effective_rune_cost(s, r, tier);
            const bool have = (tier == 0 ? s.hand_rune_0[act.param] : s.hand_rune_5[act.param]) > 0;
            if (!have || s.etched_memory < cost) break;
            step.effective_cost = cost;
            step.e2_discount = (tier == 5 && cost < 5);
            if (r != Rune::Gleam && r != Rune::Dim) {      // random outcome: the line ends here
                step.chance = true;
                step.em_after = static_cast<uint8_t>(s.etched_memory - cost);
                step.buff_after = 0.02 * static_cast<double>(s.stars_surge_stacks);
                step.tentacle_after = cfg.init_base_tentacle_dmg * (1.0 + cfg.tentacle_dmg_bonus_pct) +
                                      0.01 * cfg.def_stat * static_cast<double>(s.tentacle_pips) * (1.0 + cfg.tentacle_dmg_bonus_pct);
                pv.push_back(step);
                break;
            }
            pay_rune(s, r, tier);
            if (r == Rune::Gleam) apply_gleam(s);
            else apply_dim(s);
            shift_streak += (r == Rune::Gleam) ? 1 : -1;
        }

        step.em_after = s.etched_memory;
        step.buff_after = 0.02 * static_cast<double>(s.stars_surge_stacks);
        step.tentacle_after = (cfg.init_base_tentacle_dmg + 0.01 * cfg.def_stat * static_cast<double>(s.tentacle_pips)) *
                              (1.0 + cfg.tentacle_dmg_bonus_pct);
        pv.push_back(step);
        if (step.ends_turn) break;

        // Best reply in the new position: search_node stores it in the transposition table.
        search_node(s, cfg, obj, budget, i + 1, 0, recast_rem, shift_streak, ctx);
        if (ctx.aborted) break;
        const GameState cs = canonicalize_for_tt(s);
        Action nxt{};
        if (!tt_best_action(cs, zobrist().hash(cs), nxt)) break;
        act = nxt;
    }
    return pv;
}

SearchResult ExpectimaxSolver::analyze(
    const GameState& root_state,
    const Config& cfg,
    const ObjectiveSpec& obj,
    const SearchOptions& opts,
    std::atomic<bool>* cancel_flag
) {
    set_process_priority(opts.process_priority);
    ensure_tt(opts.tt_log2_size, compute_config_sig(cfg, obj));

    SearchResult final_res;
    if (root_state.turn > obj.horizon_turns || root_state.turn > 6) {
        return final_res;
    }

    ActionList root_list = legal_actions(root_state, 2, 0, 0);
    if (root_list.count == 0) return final_res;

    std::vector<Action> acts(root_list.items.begin(), root_list.items.begin() + root_list.count);

    const auto start = std::chrono::steady_clock::now();
    SearchContext ctx;
    ctx.start_time = start;
    ctx.check_deadline = (opts.time_limit_ms > 0);
    if (ctx.check_deadline) {
        ctx.deadline = start + std::chrono::milliseconds(opts.time_limit_ms);
    }
    ctx.cancel_flag = cancel_flag;
    ctx.base_seed = opts.seed;
    ctx.rng.seed(opts.seed);

    {
        std::vector<ActionEval> fallback;
        fallback.reserve(acts.size());
        for (const auto& a : acts) {
            EvalVec ev = fast_rollout_after_action(root_state, a, cfg, obj, evaluator_, ctx.rng);
            fallback.push_back({a, ev});
        }
        std::sort(fallback.begin(), fallback.end(), [](const ActionEval& x, const ActionEval& y) {
            return x.eval.score > y.eval.score;
        });
        final_res.ranked_actions = std::move(fallback);
        final_res.completed_pass = 1;
        acts.clear();
        for (const auto& ce : final_res.ranked_actions) acts.push_back(ce.action);
    }

    std::vector<PassBudget> passes = {
        {1, 1, 8, 8, 8, std::min(10, opts.recast_root_samples), 4, 1, 2},
        {2, 2, 32, 35, 32, std::min(28, opts.recast_root_samples), std::min(8, opts.recast_deep_samples), 2, 3},
        {3, 3, opts.beckon_exact_limit, 35, 64, opts.recast_root_samples, opts.recast_deep_samples, 2, 4}
    };
    int target_passes = std::clamp(opts.max_pass, 1, 3);
    int last_pass_idx = -1;

    for (int p_idx = 0; p_idx < target_passes; ++p_idx) {
        const PassBudget& budget = passes[p_idx];
        ctx.aborted = false;

        std::vector<ActionEval> candidates;
        candidates.reserve(acts.size());
        bool pass_exact = true;

        for (const auto& a : acts) {
            auto res = eval_action(root_state, a, cfg, obj, budget, 0, 0, budget.max_recast_depth, 0, ctx);
            if (ctx.aborted) {
                final_res.cancelled = (cancel_flag && cancel_flag->load(std::memory_order_relaxed));
                break;
            }
            candidates.push_back({a, res.eval, res.is_exact});
            pass_exact &= res.is_exact;
        }

        if (ctx.aborted) {
            break;
        }

        std::sort(candidates.begin(), candidates.end(), [](const ActionEval& x, const ActionEval& y) {
            return x.eval.score > y.eval.score;
        });

        final_res.ranked_actions = std::move(candidates);
        final_res.completed_pass = budget.report_pass;
        final_res.exact_turn_solved = pass_exact;
        last_pass_idx = p_idx;

        acts.clear();
        for (const auto& ce : final_res.ranked_actions) {
            acts.push_back(ce.action);
        }

        if (pass_exact) {
            break;
        }
    }

    if (opts.want_pv && !final_res.ranked_actions.empty()) {
        // The walk mostly reads the transposition table of the last finished pass; give it a short grace period
        // of its own in case the search itself ran into its deadline.
        ctx.aborted = false;
        ctx.check_deadline = true;
        ctx.deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(std::max(150, opts.time_limit_ms / 8));
        const PassBudget& pv_budget = passes[static_cast<size_t>(std::max(0, last_pass_idx))];
        const int n = std::min<int>(std::max(1, opts.pv_top_n), static_cast<int>(final_res.ranked_actions.size()));
        for (int i = 0; i < n; ++i) {
            auto& ae = final_res.ranked_actions[static_cast<size_t>(i)];
            ae.pv = extract_pv(root_state, ae.action, cfg, obj, pv_budget, std::max(1, opts.pv_max_len), ctx);
        }
    }

    auto end = std::chrono::steady_clock::now();
    final_res.nodes_visited = ctx.nodes;
    final_res.tt_hits = ctx.tt_hits;
    final_res.elapsed_ms = std::chrono::duration<double, std::milli>(end - start).count();
    return final_res;
}

std::vector<ActionEval> ExpectimaxSolver::rank_herald_choices(
    const GameState& state_after_pay,
    const std::array<Rune, 3>& options,
    const Config& cfg,
    const ObjectiveSpec& obj,
    const SearchOptions& opts,
    std::atomic<bool>* cancel_flag
) {
    set_process_priority(opts.process_priority);
    ensure_tt(opts.tt_log2_size, compute_config_sig(cfg, obj));

    SearchContext ctx;
    ctx.start_time = std::chrono::steady_clock::now();
    ctx.check_deadline = (opts.time_limit_ms > 0);
    if (ctx.check_deadline) {
        ctx.deadline = ctx.start_time + std::chrono::milliseconds(opts.time_limit_ms);
    }
    ctx.cancel_flag = cancel_flag;
    ctx.base_seed = opts.seed;
    ctx.rng.seed(opts.seed);

    std::vector<ActionEval> out;
    out.reserve(3);
    for (Rune r : options) {
        GameState ch = state_after_pay;
        apply_herald_choice(ch, r);
        Action a{ActionType::PlayRune0, static_cast<uint8_t>(r)};
        out.push_back({a, fast_rollout_after_action(ch, a, cfg, obj, evaluator_, ctx.rng)});
    }

    PassBudget budget{
        static_cast<uint8_t>(std::clamp(opts.max_pass, 1, 3)),
        std::clamp(opts.max_pass, 1, 3),
        opts.beckon_exact_limit,
        35,
        64,
        opts.recast_root_samples,
        opts.recast_deep_samples,
        2,
        3
    };

    std::vector<ActionEval> refined;
    refined.reserve(3);
    for (Rune r : options) {
        GameState ch = state_after_pay;
        apply_herald_choice(ch, r);
        auto res = search_node(ch, cfg, obj, budget, 1, 1, budget.max_recast_depth, 0, ctx);
        if (ctx.aborted) break;
        refined.push_back({{ActionType::PlayRune0, static_cast<uint8_t>(r)}, res.eval});
    }
    if (refined.size() == 3) {
        out = std::move(refined);
    }

    std::sort(out.begin(), out.end(), [](const ActionEval& x, const ActionEval& y) {
        return x.eval.score > y.eval.score;
    });
    return out;
}

} // namespace gtulu