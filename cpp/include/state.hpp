#pragma once

#include <array>
#include <cstdint>
#include <string>

namespace gtulu {

inline constexpr int NUM_SETS = 3;
inline constexpr int NUM_BRILLIANCE = 5;
inline constexpr int NUM_CARD_TYPES = 15; // 3 Sets * 5 Brilliances
inline constexpr int NUM_RUNE_TYPES = 7;
inline constexpr int TOTAL_DECK_CARDS = 45;

enum class Set : uint8_t {
    Antares = 0,
    Scutum = 1,
    Pleiades = 2
};

enum class Rune : uint8_t {
    Alter = 0,
    Gleam = 1,
    Dim = 2,
    Herald = 3,
    Beckon = 4,
    Expand = 5,
    Recast = 6
};

inline constexpr uint8_t make_card(Set s, uint8_t brilliance_1_to_5) {
    return static_cast<uint8_t>(static_cast<uint8_t>(s) * 5 + (brilliance_1_to_5 - 1));
}

inline constexpr Set card_set(uint8_t card_id) {
    return static_cast<Set>(card_id / 5);
}

inline constexpr uint8_t card_brilliance(uint8_t card_id) {
    return static_cast<uint8_t>((card_id % 5) + 1); // 1..5
}

struct Config {
    double atk = 194.0;
    double def_stat = 108.0;
    double init_base_tentacle_dmg = 0.0;
    double tentacle_dmg_bonus_pct = 0.0; // e.g. 0.50 for +50%
    uint8_t initial_etched_memory = 0;
    bool has_mirror = false;             // Auto-enabled if initial_etched_memory > 50
    bool has_e2 = false;

    uint8_t resolved_max_em() const {
        return (has_mirror || initial_etched_memory > 50) ? 65 : 50;
    }

    // Dimensionless scaling ratios invariant across ATK/DEF/Tentacle overrides
    double tau_from_pips(uint32_t tentacle_pips) const {
        double current_base = init_base_tentacle_dmg + 0.01 * def_stat * static_cast<double>(tentacle_pips);
        return (current_base * (1.0 + tentacle_dmg_bonus_pct)) / atk;
    }

    double delta_per_pip() const {
        return (0.01 * def_stat * (1.0 + tentacle_dmg_bonus_pct)) / atk;
    }
};

struct GameState {
    uint8_t turn = 1; // 1..6 active; 7 = Special Form finished
    uint8_t etched_memory = 0;
    uint8_t max_etched_memory = 50;
    uint8_t asterisms_played_this_turn = 0;
    bool has_e2 = false;
    bool e2_used_this_turn = false;

    uint16_t stars_surge_stacks = 0; // Each stack = +2% Stars Surge Buff
    uint32_t tentacle_pips = 0;      // Each pip = +0.01 * DEF Base Tentacle DMG

    std::array<uint8_t, NUM_CARD_TYPES> draw_hist{};
    std::array<uint8_t, NUM_CARD_TYPES> discard_hist{};
    std::array<uint8_t, NUM_CARD_TYPES> hand_ast{};
    std::array<uint8_t, NUM_RUNE_TYPES> hand_rune_5{};
    std::array<uint8_t, NUM_RUNE_TYPES> hand_rune_0{};

    uint8_t orbit_len = 0;
    std::array<uint8_t, 3> orbit_cards{};

    bool operator==(const GameState& o) const = default;

    uint32_t total_draw() const {
        uint32_t s = 0;
        for (uint8_t c : draw_hist) s += c;
        return s;
    }

    uint32_t total_discard() const {
        uint32_t s = 0;
        for (uint8_t c : discard_hist) s += c;
        return s;
    }

    uint32_t total_hand_asterisms() const {
        uint32_t s = 0;
        for (uint8_t c : hand_ast) s += c;
        return s;
    }

    uint32_t total_hand_runes() const {
        uint32_t s = 0;
        for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
            s += hand_rune_5[r] + hand_rune_0[r];
        }
        return s;
    }

    uint32_t total_asterisms_conserved() const {
        return total_draw() + total_discard() + total_hand_asterisms() + orbit_len;
    }
};

struct StepResult {
    double orbit_dmg = 0.0;
    double stars_surge_dmg = 0.0;
    double enemy_atk_red = 0.0;
    double shield_gained = 0.0;
    uint8_t stars_surge_hits = 0;
    bool is_forbidden = false;
    bool turn_ended = false;

    double total_dmg() const { return orbit_dmg + stars_surge_dmg; }
};

// Everything the UI needs to show the math of one played Asterism (filled by play_asterism on request).
struct StepBreakdown {
    uint8_t card = 0;
    uint8_t slot = 0;                    // Orbit slot filled (1..3) = number of triggers
    double orbit_mv = 0.0;               // multiplier of one trigger (9.40 / 7.20 / 4.80)
    double orbit_atk = 0.0;              // ATK used for the placement damage
    double orbit_dmg = 0.0;
    double orbit_atk_red = 0.0;
    uint32_t orbit_pips = 0;             // Tentacle pips gained by the placement (3 per Pleiades trigger)
    bool stars_surge = false;            // slot 3: the Pursuit resolved
    std::array<uint8_t, 3> orbit_cards{};
    uint8_t n_antares = 0, n_scutum = 0, n_pleiades = 0;
    uint8_t brilliance_kind = 0;         // 0 none, 1 consecutive, 2 same
    uint8_t set_kind = 0;                // 0 split (2+1), 1 mixed, 2 same
    uint8_t base_hits = 3, brilliance_bonus = 0, set_bonus = 0, hits = 0;
    double base_mv = 0.0;                // 9.60 + 1.60 x n_antares, before the buff
    double buff_before = 0.0, buff_after = 0.0;
    double eff_atk = 0.0;                // ATK, or ATK + 3 x scaled Tentacle for three Antares
    double scaled_tentacle = 0.0;
    double ss_dmg = 0.0;
    double ss_atk_red = 0.0, ss_shield = 0.0;
    uint32_t ss_pips = 0;
    std::array<double, 15> hit_mv{};     // multiplier of every hit (buff included)
    std::array<double, 15> hit_dmg{};
};

// Fast deterministic Zobrist hashing for Transposition Tables
struct ZobristTable {
    std::array<uint64_t, 8> turn{};
    std::array<uint64_t, 66> em{};
    std::array<uint64_t, 32> flags{};
    std::array<uint64_t, 256> stacks{};
    std::array<uint64_t, 512> pips{};
    std::array<std::array<uint64_t, 46>, NUM_CARD_TYPES> draw{};
    std::array<std::array<uint64_t, 46>, NUM_CARD_TYPES> discard{};
    std::array<std::array<uint64_t, 46>, NUM_CARD_TYPES> hand_ast{};
    std::array<std::array<uint64_t, 32>, NUM_RUNE_TYPES> rune_5{};
    std::array<std::array<uint64_t, 32>, NUM_RUNE_TYPES> rune_0{};
    std::array<uint64_t, 4> orbit_len{};
    std::array<std::array<uint64_t, NUM_CARD_TYPES>, 3> orbit_card{};

    ZobristTable();
    uint64_t hash(const GameState& s) const;
};

const ZobristTable& zobrist();

std::string card_to_str(uint8_t card_id);
uint8_t str_to_card(const std::string& code);
std::string rune_to_str(Rune r);
Rune str_to_rune(const std::string& code);

} // namespace gtulu