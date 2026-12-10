#pragma once

#include "search.hpp"
#include "value_net.hpp"

#include <atomic>
#include <cstdint>
#include <string>
#include <vector>

namespace gtulu {

struct BoundarySnapshot {
    GameState state;
    Config cfg;
    ObjectiveSpec obj;
};

struct SimGameStats {
    double total_dmg = 0.0;
    double total_shield = 0.0;
    double total_atk_red = 0.0;
    int total_hits = 0;
    int forbidden_count = 0;
    int pleiades_turns = 0;
    int antares_turns = 0;
    int scutum_turns = 0;
    int mixed_turns = 0;
    uint8_t final_em = 0;
    uint16_t final_stacks = 0;
    uint32_t final_pips = 0;
};

struct SimCampaignResult {
    std::vector<SimGameStats> games;
    std::vector<BoundarySnapshot> snapshots;
    double elapsed_ms = 0.0;
};

struct BellmanSample {
    std::array<float, VN_IN_DIM> features{};
    std::array<float, 4> targets{}; // [log(true_dmg / base_dmg), (true_hits - base_hits)/rem_turns, (true_shield - base_shield)/def, (true_atk_red - base_atk_red)/def]
    double true_total_dmg = 0.0;
    double true_total_hits = 0.0;
};

// Simulates N full 6-turn games in parallel using C++ threads (policy = "greedy" | "solver")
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
    std::atomic<bool>* cancel_flag = nullptr
);

// Computes Bellman targets for Turn t boundary snapshots using ExpectimaxSolver + ValueNet(t+1)
std::vector<BellmanSample> generate_bellman_targets(
    const std::vector<BoundarySnapshot>& batch,
    int draws_per_state,
    const SearchOptions& opts,
    const ValueNetEvaluator* evaluator,
    int num_threads,
    uint64_t seed,
    std::atomic<bool>* cancel_flag = nullptr
);

} // namespace gtulu