#pragma once

#include "state.hpp"
#include <array>
#include <string>

namespace gtulu {

struct ObjectiveSpec {
    double w_dmg = 1.0;
    double w_hits = 1e-3;
    double w_shield = 0.0;
    double w_atk_red = 0.0;
    uint8_t horizon_turns = 6; // 1..6 turns total combat length
    bool single_turn_only = false;
    double single_turn_em_bonus = 0.0;

    static ObjectiveSpec max_dmg(uint8_t horizon = 6) {
        ObjectiveSpec o;
        o.w_dmg = 1.0;
        o.w_hits = 1e-3;
        o.horizon_turns = horizon;
        return o;
    }

    static ObjectiveSpec max_hits(uint8_t horizon = 6) {
        ObjectiveSpec o;
        o.w_dmg = 1e-6;
        o.w_hits = 1.0;
        o.horizon_turns = horizon;
        return o;
    }
};

struct EvalVec {
    double score = 0.0;
    double total_dmg = 0.0;
    double turn_dmg = 0.0;
    double turn_hits = 0.0;
    double total_hits = 0.0;
    double prob_15_hits = 0.0;
    double prob_12plus_hits = 0.0;
    double end_em = 0.0;
    double shield = 0.0;
    double atk_red = 0.0;

    void add_weighted(const EvalVec& o, double w) {
        score += w * o.score;
        total_dmg += w * o.total_dmg;
        turn_dmg += w * o.turn_dmg;
        turn_hits += w * o.turn_hits;
        total_hits += w * o.total_hits;
        prob_15_hits += w * o.prob_15_hits;
        prob_12plus_hits += w * o.prob_12plus_hits;
        end_em += w * o.end_em;
        shield += w * o.shield;
        atk_red += w * o.atk_red;
    }

    void add_step(const StepResult& r, const ObjectiveSpec& obj) {
        turn_dmg += r.total_dmg();
        total_dmg += r.total_dmg();
        turn_hits += static_cast<double>(r.stars_surge_hits);
        total_hits += static_cast<double>(r.stars_surge_hits);
        if (r.stars_surge_hits == 15) prob_15_hits += 1.0;
        if (r.stars_surge_hits >= 12) prob_12plus_hits += 1.0;
        shield += r.shield_gained;
        atk_red += r.enemy_atk_red;
        score += obj.w_dmg * r.total_dmg()
               + obj.w_hits * static_cast<double>(r.stars_surge_hits)
               + obj.w_shield * r.shield_gained
               + obj.w_atk_red * r.enemy_atk_red;
    }
};

class TurnBoundaryEvaluator {
public:
    virtual ~TurnBoundaryEvaluator() = default;
    virtual EvalVec evaluate_boundary(const GameState& s, const Config& cfg, const ObjectiveSpec& obj) const = 0;
};

class AnalyticalEvaluator final : public TurnBoundaryEvaluator {
public:
    EvalVec evaluate_boundary(const GameState& s, const Config& cfg, const ObjectiveSpec& obj) const override;
};

} // namespace gtulu