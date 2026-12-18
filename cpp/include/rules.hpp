#pragma once

#include "state.hpp"
#include <array>
#include <cstdint>
#include <random>
#include <vector>

namespace gtulu {

// Initialize fresh 45-card combat start state
GameState create_initial_state(const Config& cfg);

void gain_etched_memory(GameState& s, uint32_t amount);
uint8_t get_effective_rune_cost(const GameState& s, Rune r, uint8_t cost_tier);

// RNG-driven actions (for simulation / rollouts / MCTS)
void draw_asterisms(GameState& s, int count, std::mt19937_64& rng);
void start_turn_rng(GameState& s, std::mt19937_64& rng);

// Manual/deterministic actions (for Live Advisor / Replay / Unit Tests)
void apply_manual_draw(GameState& s, const std::vector<uint8_t>& drawn_cards);
void start_turn_manual(GameState& s, const std::array<uint8_t, 4>& ast_cards, Rune r0, Rune r1);

StepResult play_asterism(GameState& s, const Config& cfg, uint8_t card_id, StepBreakdown* bd = nullptr);

// Play a Rune and pay cost (non-Herald Runes resolve immediately via RNG;
// for Herald, call pay_rune_only + apply_herald_choice or play_rune_rng)
void pay_rune(GameState& s, Rune r, uint8_t cost_tier);
void play_rune_rng(GameState& s, Rune r, uint8_t cost_tier, std::mt19937_64& rng, int herald_pick_idx = 0);

// Deterministic / manual helpers for Live Advisor & exact tree expansion
void apply_gleam(GameState& s);
void apply_dim(GameState& s);
void apply_alter_rng(GameState& s, std::mt19937_64& rng);
void apply_alter_manual(GameState& s, const std::array<uint8_t, NUM_CARD_TYPES>& new_hand_ast);
void apply_herald_choice(GameState& s, Rune chosen_rune);
void apply_expand_manual(GameState& s, const std::array<Rune, 3>& runes);
uint32_t clear_for_recast_before_refill(GameState& s);
void apply_recast_manual(GameState& s, const std::array<uint8_t, 4>& drawn_ast, Rune r0, Rune r1);

void resolve_stars_surge(GameState& s, const Config& cfg, StepResult& out, StepBreakdown* bd = nullptr);
void end_turn(GameState& s, StepResult& out);

// Helper combinatorics
std::array<Rune, 3> sample_3_distinct_runes(std::mt19937_64& rng);
std::array<Rune, 2> sample_2_distinct_runes(std::mt19937_64& rng);

} // namespace gtulu