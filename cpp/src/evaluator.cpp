#include "evaluator.hpp"
#include <algorithm>
#include <array>
#include <cmath>

namespace gtulu {

namespace {

double set_mono_prob_4card(const std::array<double, NUM_CARD_TYPES>& pool, double total_cards, int st) {
    if (total_cards < 4.0) return 0.10;
    double cs = 0.0;
    for (int b = 0; b < NUM_BRILLIANCE; ++b) {
        cs += pool[st * 5 + b];
    }
    double denom = total_cards * (total_cards - 1.0) * (total_cards - 2.0) * (total_cards - 3.0) / 24.0;
    if (denom <= 0.0) return 0.10;
    double c3 = (cs >= 3.0) ? (cs * (cs - 1.0) * (cs - 2.0) / 6.0) * std::max(0.0, total_cards - cs) : 0.0;
    double c4 = (cs >= 4.0) ? (cs * (cs - 1.0) * (cs - 2.0) * (cs - 3.0) / 24.0) : 0.0;
    return std::clamp((c3 + c4) / denom, 0.0, 1.0);
}

} // namespace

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

    // Next-turn pool (`draw_hist` if >= 4 cards remain, blended with `discard_hist` on imminent reshuffle)
    const uint32_t draw_sz = s.total_draw();
    const uint32_t disc_sz = s.total_discard();
    std::array<double, NUM_CARD_TYPES> next_pool{};
    std::array<double, NUM_CARD_TYPES> tot_pool{};
    double next_total = 0.0;
    double tot_total = 0.0;

    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        tot_pool[c] = static_cast<double>(s.draw_hist[c] + s.discard_hist[c]);
        tot_total += tot_pool[c];
        if (draw_sz >= 4) {
            next_pool[c] = static_cast<double>(s.draw_hist[c]);
            next_total += next_pool[c];
        } else if (draw_sz + disc_sz > 0) {
            next_pool[c] = static_cast<double>(s.draw_hist[c]) + static_cast<double>(s.discard_hist[c]);
            next_total += next_pool[c];
        }
    }

    // Exact 0-Rune mono-Set probabilities for next turn vs total remaining deck
    const double pA_next = set_mono_prob_4card(next_pool, next_total, 0);
    const double pS_next = set_mono_prob_4card(next_pool, next_total, 1);
    const double pP_next = set_mono_prob_4card(next_pool, next_total, 2);
    const double pA_tot = set_mono_prob_4card(tot_pool, tot_total, 0);
    const double pS_tot = set_mono_prob_4card(tot_pool, tot_total, 1);
    const double pP_tot = set_mono_prob_4card(tot_pool, tot_total, 2);

    const double w_next = 1.0 / static_cast<double>(rem_turns);
    const double pA_0em = w_next * pA_next + (1.0 - w_next) * pA_tot;
    const double pS_0em = w_next * pS_next + (1.0 - w_next) * pS_tot;
    const double pP_0em = w_next * pP_next + (1.0 - w_next) * pP_tot;
    const double p_any_mono_0em = std::clamp(pA_0em + pS_0em + pP_0em, 0.05, 0.96);

    // Clustering bonus from next-turn + total deck triples
    double triple_synergy = 0.0;
    const auto& clus_pool = (rem_turns == 1 && draw_sz >= 4) ? next_pool : tot_pool;
    const double clus_scale = (rem_turns == 1 && draw_sz >= 4) ? (45.0 / std::max(4.0, next_total)) : 1.0;
    for (int st = 0; st < NUM_SETS; ++st) {
        for (int b = 0; b < NUM_BRILLIANCE; ++b) {
            double c = clus_pool[st * 5 + b] * clus_scale;
            if (c >= 3.0) {
                triple_synergy += c * (c - 1.0) * (c - 2.0) / 6.0;
            }
        }
    }
    const double cluster_bonus = std::clamp((triple_synergy - 15.0) * 0.05, -0.8, 1.8);

    // Effective playable Runes per turn (zero Aftershock credit on the final turn!)
    const double em_d = static_cast<double>(s.etched_memory);
    double eff_runes = 0.0;
    if (rem_turns == 1) {
        const double min_cost = s.has_e2 ? 3.0 : 5.0;
        if (em_d >= min_cost) {
            const double first_eff = s.has_e2 ? 3.8 : 5.0;
            eff_runes = (em_d < first_eff)
                ? 0.72
                : (1.0 + std::max(0.0, (em_d - first_eff) / 5.0));
        }
    } else {
        const double trans_frac = static_cast<double>(rem_turns - 1) / static_cast<double>(rem_turns);
        const double aftershock_per_turn = 1.60 * std::exp(-0.05 * em_d) * trans_frac;
        const double em_budget_per_turn = (em_d / static_cast<double>(rem_turns)) + aftershock_per_turn;
        const double avg_rune_cost = s.has_e2 ? 4.15 : 5.0;
        eff_runes = em_budget_per_turn / avg_rune_cost;
    }

    // Smooth non-saturating curves across EM = 0..65
    const double base_hits_0em = std::clamp(7.45 + cluster_bonus, 6.0, 11.5);
    const double avg_hits = std::clamp(
        base_hits_0em + (14.80 - base_hits_0em) * (1.0 - std::exp(-0.62 * eff_runes)),
        6.0,
        14.8
    );
    const double total_future_hits = avg_hits * static_cast<double>(rem_turns);

    const double mono_A = 1.0 - (1.0 - pA_0em) * std::exp(-0.72 * eff_runes);
    const double mono_P = 1.0 - (1.0 - pP_0em) * std::exp(-0.72 * eff_runes);
    const double mono_any = 1.0 - (1.0 - p_any_mono_0em) * std::exp(-0.78 * eff_runes);
    const double hit_ratio = avg_hits / 15.0;

    double best_future_dmg = 0.0;
    double best_future_shield = 0.0;
    double best_future_atk_red = 0.0;

    const double base_tau = cfg.tau_from_pips(s.tentacle_pips);
    const double delta = cfg.delta_per_pip();
    const double base_buff = 0.02 * static_cast<double>(s.stars_surge_stacks);

    for (int p = 0; p <= rem_turns; ++p) {
        const int a = rem_turns - p;
        double cur_tau = base_tau;
        double cur_buff = base_buff;
        double dmg_sum = 0.0;

        for (int i = 0; i < p; ++i) {
            const double p_succ = mono_P;
            const double p_alt = std::max(0.0, mono_any - p_succ);
            const double orbit_mv = 28.8 * p_succ + 56.4 * (p_alt * 0.5) + 42.0 * (1.0 - p_succ - 0.5 * p_alt);
            const double buff_gain = 0.02 * avg_hits * p_succ;
            const double avg_turn_buff = cur_buff + 0.5 * buff_gain;
            const double ss_mv = avg_hits * (9.60 + 1.60 * (3.0 * p_alt * 0.5 + 1.15 * (1.0 - mono_any))) * (1.0 + avg_turn_buff);
            dmg_sum += cfg.atk * (orbit_mv + ss_mv);

            cur_buff += buff_gain;
            const double pips_gain = (18.0 + 3.0 * avg_hits) * p_succ + 5.5 * (1.0 - p_succ);
            cur_tau += delta * pips_gain;
        }

        for (int i = 0; i < a; ++i) {
            const double p_succ = mono_A;
            const double p_alt_p = std::max(0.0, mono_any - p_succ) * 0.5;
            const double orbit_mv = 56.4 * p_succ + 28.8 * p_alt_p + 42.0 * (1.0 - p_succ - p_alt_p);
            const double eff_atk_mult = p_succ * (1.0 + 3.0 * cur_tau) + (1.0 - p_succ) * 1.0;
            const double ss_mv = avg_hits * (9.60 + 1.60 * (3.0 * p_succ + 1.15 * (1.0 - p_succ - p_alt_p))) * (1.0 + cur_buff);
            dmg_sum += cfg.atk * (orbit_mv + eff_atk_mult * ss_mv);

            // If we brick mono-A into mono-P or mixed, pips/buff still tick slightly
            cur_buff += 0.02 * avg_hits * p_alt_p * 0.5;
            cur_tau += delta * (5.5 * (1.0 - p_succ));
        }

        const double shield_est = (obj.w_shield > 0.0) ? (static_cast<double>(rem_turns) * 0.18 * cfg.def_stat * avg_hits * 0.3) : 0.0;
        const double atk_red_est = (obj.w_atk_red > 0.0) ? (static_cast<double>(rem_turns) * 0.50 * cfg.def_stat * hit_ratio) : 0.0;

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