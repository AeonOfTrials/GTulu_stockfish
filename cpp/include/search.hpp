#pragma once

#include "evaluator.hpp"
#include "rules.hpp"
#include "state.hpp"

#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <random>
#include <string>
#include <vector>

namespace gtulu {

struct CancelToken {
    std::atomic<bool> flag{false};
    void cancel() { flag.store(true, std::memory_order_relaxed); }
    void reset() { flag.store(false, std::memory_order_relaxed); }
    bool is_cancelled() const { return flag.load(std::memory_order_relaxed); }
};

enum class ActionType : uint8_t {
    PlayAsterism = 0,
    PlayRune5    = 1,
    PlayRune0    = 2
};

struct Action {
    ActionType type = ActionType::PlayAsterism;
    uint8_t param = 0;

    bool operator==(const Action& o) const = default;
    std::string to_string() const;
};

// One step of a principal variation: what to play, what it costs, and (for Asterisms) the math behind it.
struct PVStep {
    Action action;
    uint8_t effective_cost = 0;      // EM paid (Runes); 0 for Asterisms
    bool e2_discount = false;        // E2's -2 applied to this Rune
    bool chance = false;             // random outcome (Herald / Beckon / Expand / Alter / Recast): the line stops here
    bool ends_turn = false;          // this Asterism completed the Orbit (Stars Surge resolved)
    bool has_breakdown = false;
    StepBreakdown breakdown{};
    uint8_t runes_left = 0;          // unplayed Runes discarded at turn end (the Aftershock source)
    uint8_t aftershock = 0;          // EM actually gained from them
    uint8_t em_after = 0;            // Etched Memory after this step
    double buff_after = 0.0;         // Stars Surge buff B after this step
    double tentacle_after = 0.0;     // scaled Tentacle DMG after this step
};

struct ActionEval {
    Action action;
    EvalVec eval;
    bool exact = false;              // solved exactly (no sampling anywhere below this action)
    std::vector<PVStep> pv;          // filled when SearchOptions::want_pv is set
};

struct SearchOptions {
    int time_limit_ms = 2500;
    int max_pass = 3;
    int tt_log2_size = 16;
    int recast_root_samples = 64;
    int recast_deep_samples = 16;
    int beckon_exact_limit = 120;
    uint64_t seed = 0x9E3779B97F4A7C15ULL;
    std::string process_priority = "below_normal";
    bool want_pv = false;            // also return the principal variation of the best actions
    int pv_top_n = 5;                // ... for this many ranked actions
    int pv_max_len = 12;
};

struct SearchResult {
    std::vector<ActionEval> ranked_actions;
    uint64_t nodes_visited = 0;
    uint64_t tt_hits = 0;
    double elapsed_ms = 0.0;
    int completed_pass = 0;
    bool exact_turn_solved = false;
    bool cancelled = false;
};

class ExpectimaxSolver {
public:
    explicit ExpectimaxSolver(const TurnBoundaryEvaluator* evaluator = nullptr);

    void set_evaluator(const TurnBoundaryEvaluator* evaluator);
    void clear_tt();

    SearchResult analyze(
        const GameState& root_state,
        const Config& cfg,
        const ObjectiveSpec& obj,
        const SearchOptions& opts,
        std::atomic<bool>* cancel_flag = nullptr
    );

    std::vector<ActionEval> rank_herald_choices(
        const GameState& state_after_pay,
        const std::array<Rune, 3>& options,
        const Config& cfg,
        const ObjectiveSpec& obj,
        const SearchOptions& opts,
        std::atomic<bool>* cancel_flag = nullptr
    );

private:
    struct ActionList {
        std::array<Action, 29> items{};
        int count = 0;
        void push(Action a) { items[count++] = a; }
    };

    struct TTEntry {
        uint64_t hash = 0;
        GameState state{};
        EvalVec eval{};
        uint8_t quality = 0;
        uint8_t recast_rem_tag = 0;
        bool valid = false;
        Action best_action{};
        bool has_best = false;
    };

    struct PassBudget {
        uint8_t quality = 1;
        int report_pass = 1;
        int beckon_cap = 8;
        int expand_cap = 8;
        int alter_cap = 8;
        int recast_root_samples = 10;
        int recast_deep_samples = 4;
        int max_recast_depth = 1;
        int max_stoch_depth = 2;
    };

    struct SearchContext {
        std::chrono::steady_clock::time_point start_time;
        std::chrono::steady_clock::time_point deadline;
        bool check_deadline = false;
        std::atomic<bool>* cancel_flag = nullptr;
        uint64_t base_seed = 0;
        std::mt19937_64 rng;
        uint64_t nodes = 0;
        uint64_t tt_hits = 0;
        bool aborted = false;

        bool should_abort() {
            if (aborted) return true;
            if ((nodes & 255ULL) == 0) {
                if (cancel_flag && cancel_flag->load(std::memory_order_relaxed)) {
                    aborted = true;
                    return true;
                }
                if (check_deadline && std::chrono::steady_clock::now() >= deadline) {
                    aborted = true;
                    return true;
                }
            }
            return false;
        }
    };

    struct NodeResult {
        EvalVec eval;
        bool is_exact = false;
    };

    AnalyticalEvaluator default_eval_;
    const TurnBoundaryEvaluator* evaluator_ = nullptr;
    std::vector<TTEntry> tt_;
    uint64_t tt_mask_ = 0;
    uint64_t tt_sig_ = 0;

    void ensure_tt(int log2_size, uint64_t sig);
    bool tt_lookup(const GameState& s, uint64_t h, uint8_t req_quality, uint8_t rem_tag, EvalVec& out, bool& exact_out);
    void tt_store(const GameState& s, uint64_t h, const EvalVec& val, uint8_t quality, uint8_t rem_tag, const Action* best = nullptr);
    bool tt_best_action(const GameState& s, uint64_t h, Action& out) const;

    ActionList legal_actions(const GameState& s, int recast_rem, int depth, int shift_streak = 0) const;

    NodeResult solve_deterministic_asterisms(
        const GameState& s,
        const Config& cfg,
        const ObjectiveSpec& obj,
        SearchContext& ctx,
        Action* best_out = nullptr
    ) const;

    NodeResult eval_action(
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
    );

    NodeResult search_node(
        const GameState& s,
        const Config& cfg,
        const ObjectiveSpec& obj,
        const PassBudget& budget,
        int depth,
        int stoch_depth,
        int recast_rem,
        int shift_streak,
        SearchContext& ctx
    );

    NodeResult eval_herald_fixed_point(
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
    );

    // Follow the best deterministic replies after `first`; stops at the first random outcome or the end of the turn.
    std::vector<PVStep> extract_pv(
        const GameState& root,
        const Action& first,
        const Config& cfg,
        const ObjectiveSpec& obj,
        const PassBudget& budget,
        int max_len,
        SearchContext& ctx
    );
};

} // namespace gtulu