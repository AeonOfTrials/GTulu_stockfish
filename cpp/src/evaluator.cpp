#include "evaluator.hpp"
#include <algorithm>
#include <cmath>

namespace gtulu {

EvalVec AnalyticalEvaluator::evaluate_boundary(
    const GameState& s,
    const Config& cfg,
    const ObjectiveSpec& obj
) const {
    EvalVec v;
    v.end_em = static_cast<double>(s.etched_memory);

    if (obj.single_turn_only) {
        v.score = obj.single_turn_em_bonus * static_cast<double>(s.etched_memory);
        return v;
    }

    const int max_t = std::clamp(static_cast<int>(obj.horizon_turns), 1, 6);
    if (static_cast<int>(s.turn) > max_t) {
        return v;
    }

    const int rem_turns = (max_t + 1) - static_cast<int>(s.turn); // 1..6 remaining turns

    double triple_synergy = 0.0;
    for (int st = 0; st < NUM_SETS; ++st) {
        for (int b = 0; b < NUM_BRILLIANCE; ++b) {
            uint32_t c = s.draw_hist[st * 5 + b] + s.discard_hist[st * 5 + b];
            if (c >= 3) {
                triple_synergy += static_cast<double>(c * (c - 1) * (c - 2)) / 6.0;
            }
        }
    }
    double cluster_bonus = std::clamp((triple_synergy - 15.0) * 0.05, -1.0, 2.0);

    double avg_em_per_turn = (static_cast<double>(s.etched_memory) / static_cast<double>(rem_turns)) + 1.8;
    double e2_factor = s.has_e2 ? 1.25 : 1.0;
    double rune_boost = std::min(5.0, 0.42 * avg_em_per_turn * e2_factor);

    double avg_hits = std::clamp(8.3 + rune_boost + cluster_bonus, 6.0, 14.5);
    double total_future_hits = avg_hits * static_cast<double>(rem_turns);

    double best_future_dmg = 0.0;
    double best_future_shield = 0.0;
    double best_future_atk_red = 0.0;

    double mono_success = std::clamp(0.45 + 0.055 * avg_em_per_turn * e2_factor, 0.40, 0.96);
    double hit_ratio = avg_hits / 15.0;

    const double base_tau = cfg.tau_from_pips(s.tentacle_pips);
    const double delta = cfg.delta_per_pip();
    const double base_buff = 0.02 * static_cast<double>(s.stars_surge_stacks);

    for (int p = 0; p <= rem_turns; ++p) {
        int a = rem_turns - p;
        double cur_tau = base_tau;
        double cur_buff = base_buff;
        double dmg_sum = 0.0;

        for (int i = 0; i < p; ++i) {
            double orbit_mv = 28.8 * mono_success + 42.0 * (1.0 - mono_success);
            double turn_hits = avg_hits;
            double buff_gain = 0.02 * turn_hits * mono_success;
            double avg_turn_buff = cur_buff + 0.5 * buff_gain;
            double ss_mv = turn_hits * (9.60 + 1.60 * 3.0 * (1.0 - mono_success) * 0.35) * (1.0 + avg_turn_buff);
            dmg_sum += cfg.atk * (orbit_mv + ss_mv);

            cur_buff += buff_gain;
            double pips_gain = (18.0 + 3.0 * turn_hits) * mono_success + 6.0 * (1.0 - mono_success);
            cur_tau += delta * pips_gain;
        }

        for (int i = 0; i < a; ++i) {
            double orbit_mv = 56.4 * mono_success + 42.0 * (1.0 - mono_success);
            double ss_hits = avg_hits;
            double eff_atk_mult = mono_success * (1.0 + 3.0 * cur_tau) + (1.0 - mono_success) * 1.0;
            double ss_mv = ss_hits * (9.60 + 1.60 * (3.0 * mono_success + 1.2 * (1.0 - mono_success))) * (1.0 + cur_buff);
            dmg_sum += cfg.atk * (orbit_mv + eff_atk_mult * ss_mv);
        }

        double shield_est = (obj.w_shield > 0.0) ? (static_cast<double>(rem_turns) * 0.18 * cfg.def_stat * avg_hits * 0.3) : 0.0;
        double atk_red_est = (obj.w_atk_red > 0.0) ? (static_cast<double>(rem_turns) * 0.50 * cfg.def_stat * hit_ratio) : 0.0;

        if (dmg_sum > best_future_dmg) {
            best_future_dmg = dmg_sum;
            best_future_shield = shield_est;
            best_future_atk_red = atk_red_est;
        }
    }

    v.total_dmg = best_future_dmg;
    v.total_hits = total_future_hits;
    v.shield = best_future_shield;
    v.atk_red = best_future_atk_red;
    v.score = obj.w_dmg * v.total_dmg
            + obj.w_hits * v.total_hits
            + obj.w_shield * v.shield
            + obj.w_atk_red * v.atk_red;
    return v;
}

} // namespace gtulu