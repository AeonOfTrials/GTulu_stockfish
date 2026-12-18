#include "rules.hpp"

#include <algorithm>
#include <cctype>
#include <numeric>
#include <stdexcept>

namespace gtulu {

namespace {

constexpr uint64_t splitmix64(uint64_t& x) {
    uint64_t z = (x += 0x9e3779b97f4a7c15ULL);
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
}

inline int popcount5(uint8_t mask) {
    int c = 0;
    for (int i = 0; i < 5; ++i) {
        c += (mask >> i) & 1;
    }
    return c;
}

inline bool is_circular_consecutive(uint8_t b_mask) {
    // {0,1,2}=7, {1,2,3}=14, {2,3,4}=28, {3,4,0}=25, {4,0,1}=19
    return b_mask == 7 || b_mask == 14 || b_mask == 28 || b_mask == 25 || b_mask == 19;
}

} // namespace

ZobristTable::ZobristTable() {
    uint64_t seed = 0x4754756c75534631ULL;
    for (auto& v : turn) v = splitmix64(seed);
    for (auto& v : em) v = splitmix64(seed);
    for (auto& v : flags) v = splitmix64(seed);
    for (auto& v : stacks) v = splitmix64(seed);
    for (auto& v : pips) v = splitmix64(seed);
    for (auto& row : draw) for (auto& v : row) v = splitmix64(seed);
    for (auto& row : discard) for (auto& v : row) v = splitmix64(seed);
    for (auto& row : hand_ast) for (auto& v : row) v = splitmix64(seed);
    for (auto& row : rune_5) for (auto& v : row) v = splitmix64(seed);
    for (auto& row : rune_0) for (auto& v : row) v = splitmix64(seed);
    for (auto& v : orbit_len) v = splitmix64(seed);
    for (auto& row : orbit_card) for (auto& v : row) v = splitmix64(seed);
}

const ZobristTable& zobrist() {
    static const ZobristTable tbl;
    return tbl;
}

uint64_t ZobristTable::hash(const GameState& s) const {
    uint64_t h = 0;
    h ^= turn[s.turn < 8 ? s.turn : 7];
    h ^= em[s.etched_memory <= 65 ? s.etched_memory : 65];
    uint8_t fl = static_cast<uint8_t>(
        (s.has_e2 ? 1 : 0) |
        ((s.e2_used_this_turn ? 1 : 0) << 1) |
        ((s.asterisms_played_this_turn & 3) << 2) |
        ((s.max_etched_memory == 65 ? 1 : 0) << 4)
    );
    h ^= flags[fl];
    h ^= stacks[s.stars_surge_stacks < 256 ? s.stars_surge_stacks : (s.stars_surge_stacks & 255)];
    h ^= pips[s.tentacle_pips < 512 ? s.tentacle_pips : (s.tentacle_pips & 511)];
    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        h ^= draw[c][s.draw_hist[c]];
        h ^= discard[c][s.discard_hist[c]];
        h ^= hand_ast[c][s.hand_ast[c]];
    }
    for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
        h ^= rune_5[r][s.hand_rune_5[r] < 32 ? s.hand_rune_5[r] : 31];
        h ^= rune_0[r][s.hand_rune_0[r] < 32 ? s.hand_rune_0[r] : 31];
    }
    h ^= orbit_len[s.orbit_len];
    for (uint8_t i = 0; i < s.orbit_len; ++i) {
        h ^= orbit_card[i][s.orbit_cards[i]];
    }
    return h;
}

std::string card_to_str(uint8_t card_id) {
    if (card_id >= NUM_CARD_TYPES) throw std::invalid_argument("Invalid card_id");
    static constexpr char SET_CH[3] = {'A', 'S', 'P'};
    return std::string(1, SET_CH[card_id / 5]) + std::to_string((card_id % 5) + 1);
}

uint8_t str_to_card(const std::string& code) {
    if (code.size() != 2) throw std::invalid_argument("Invalid card code: " + code);
    char sc = static_cast<char>(std::toupper(static_cast<unsigned char>(code[0])));
    char bc = code[1];
    Set s;
    if (sc == 'A') s = Set::Antares;
    else if (sc == 'S') s = Set::Scutum;
    else if (sc == 'P') s = Set::Pleiades;
    else throw std::invalid_argument("Unknown set in card code: " + code);

    if (bc < '1' || bc > '5') throw std::invalid_argument("Invalid brilliance in card code: " + code);
    return make_card(s, static_cast<uint8_t>(bc - '0'));
}

std::string rune_to_str(Rune r) {
    switch (r) {
        case Rune::Alter:  return "AL";
        case Rune::Gleam:  return "GL";
        case Rune::Dim:    return "DI";
        case Rune::Herald: return "HE";
        case Rune::Beckon: return "BE";
        case Rune::Expand: return "EX";
        case Rune::Recast: return "RE";
    }
    throw std::invalid_argument("Invalid Rune");
}

Rune str_to_rune(const std::string& code) {
    std::string up;
    up.reserve(code.size());
    for (char ch : code) up.push_back(static_cast<char>(std::toupper(static_cast<unsigned char>(ch))));
    if (up == "AL" || up == "ALTER")  return Rune::Alter;
    if (up == "GL" || up == "GLEAM")  return Rune::Gleam;
    if (up == "DI" || up == "DIM")    return Rune::Dim;
    if (up == "HE" || up == "HERALD") return Rune::Herald;
    if (up == "BE" || up == "BECKON") return Rune::Beckon;
    if (up == "EX" || up == "EXPAND") return Rune::Expand;
    if (up == "RE" || up == "RECAST") return Rune::Recast;
    throw std::invalid_argument("Unknown rune code: " + code);
}

GameState create_initial_state(const Config& cfg) {
    GameState s;
    s.turn = 1;
    s.max_etched_memory = cfg.resolved_max_em();
    s.etched_memory = std::min<uint8_t>(s.max_etched_memory, cfg.initial_etched_memory);
    s.has_e2 = cfg.has_e2;
    s.draw_hist.fill(3); // 15 card types * 3 copies = 45 cards
    return s;
}

void gain_etched_memory(GameState& s, uint32_t amount) {
    uint32_t next = static_cast<uint32_t>(s.etched_memory) + amount;
    s.etched_memory = static_cast<uint8_t>(std::min<uint32_t>(s.max_etched_memory, next));
}

uint8_t get_effective_rune_cost(const GameState& s, Rune /*r*/, uint8_t cost_tier) {
    if (cost_tier == 0) return 0;
    if (cost_tier != 5) throw std::invalid_argument("Rune cost_tier must be 0 or 5");
    if (s.has_e2 && !s.e2_used_this_turn && s.asterisms_played_this_turn >= 2) {
        return 3;
    }
    return 5;
}

void draw_asterisms(GameState& s, int count, std::mt19937_64& rng) {
    for (int i = 0; i < count; ++i) {
        uint32_t total = s.total_draw();
        if (total == 0) {
            uint32_t disc = s.total_discard();
            if (disc == 0) break;
            s.draw_hist = s.discard_hist;
            s.discard_hist.fill(0);
            total = disc;
        }
        std::uniform_int_distribution<uint32_t> dist(0, total - 1);
        uint32_t pick = dist(rng);
        for (int c = 0; c < NUM_CARD_TYPES; ++c) {
            if (pick < s.draw_hist[c]) {
                --s.draw_hist[c];
                ++s.hand_ast[c];
                break;
            }
            pick -= s.draw_hist[c];
        }
    }
}


void apply_manual_draw(GameState& s, const std::vector<uint8_t>& drawn_cards) {
    std::array<uint8_t, NUM_CARD_TYPES> req{};
    for (uint8_t c : drawn_cards) {
        if (c >= NUM_CARD_TYPES) throw std::invalid_argument("Invalid card id in manual draw");
        ++req[c];
    }

    // Transactional (TX-1): validation and the reshuffle run on local copies and are committed
    // only at the very end, so a rejected draw never leaves `s` half-updated.
    auto draw = s.draw_hist;
    auto discard = s.discard_hist;
    auto hand = s.hand_ast;

    uint32_t draw_rem = 0;
    for (uint8_t v : draw) draw_rem += v;
    const bool reshuffle = draw_rem < static_cast<uint32_t>(drawn_cards.size());

    if (reshuffle) {
        // Every card still in the draw pile must be part of this draw before the discard pile is shuffled in.
        for (int c = 0; c < NUM_CARD_TYPES; ++c) {
            if (draw[c] > req[c]) {
                throw std::runtime_error("Reshuffle mismatch: remaining draw_hist card missing from drawn_cards: " + card_to_str(static_cast<uint8_t>(c)));
            }
        }
        for (int c = 0; c < NUM_CARD_TYPES; ++c) {
            req[c] = static_cast<uint8_t>(req[c] - draw[c]);
            hand[c] = static_cast<uint8_t>(hand[c] + draw[c]);
            draw[c] = 0;
        }
        draw = discard;
        discard.fill(0);
    }

    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        if (req[c] > draw[c]) {
            throw std::runtime_error(
                std::string(reshuffle ? "Post-reshuffle card unavailable in discard_hist: "
                                      : "Manual draw card unavailable in draw_hist: ") +
                card_to_str(static_cast<uint8_t>(c)));
        }
    }
    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        draw[c] = static_cast<uint8_t>(draw[c] - req[c]);
        hand[c] = static_cast<uint8_t>(hand[c] + req[c]);
    }

    s.draw_hist = draw;
    s.discard_hist = discard;
    s.hand_ast = hand;
}

void start_turn_rng(GameState& s, std::mt19937_64& rng) {
    if (s.turn > 6) throw std::runtime_error("Special form already ended (turn > 6)");
    s.asterisms_played_this_turn = 0;
    s.e2_used_this_turn = false;
    draw_asterisms(s, 4, rng);
    std::uniform_int_distribution<int> r_dist(0, NUM_RUNE_TYPES - 1);
    for (int i = 0; i < 2; ++i) {
        ++s.hand_rune_5[r_dist(rng)]; // Turn start allows duplicate Runes
    }
}

void start_turn_manual(GameState& s, const std::array<uint8_t, 4>& ast_cards, Rune r0, Rune r1) {
    if (s.turn > 6) throw std::runtime_error("Special form already ended (turn > 6)");
    apply_manual_draw(s, {ast_cards[0], ast_cards[1], ast_cards[2], ast_cards[3]});   // throws before mutating
    s.asterisms_played_this_turn = 0;
    s.e2_used_this_turn = false;
    ++s.hand_rune_5[static_cast<uint8_t>(r0)];
    ++s.hand_rune_5[static_cast<uint8_t>(r1)];
}

StepResult play_asterism(GameState& s, const Config& cfg, uint8_t card_id, StepBreakdown* bd) {
    if (card_id >= NUM_CARD_TYPES) throw std::invalid_argument("Invalid card_id");
    if (s.hand_ast[card_id] == 0) throw std::runtime_error("Card not in hand: " + card_to_str(card_id));
    if (s.orbit_len >= 3) throw std::runtime_error("Orbit already full");

    --s.hand_ast[card_id];
    s.orbit_cards[s.orbit_len] = card_id;
    ++s.orbit_len;
    ++s.asterisms_played_this_turn;

    const uint8_t triggers = s.orbit_len; // 1, 2, or 3
    StepResult out;
    const Set st = card_set(card_id);
    if (st == Set::Antares) {
        out.orbit_dmg = static_cast<double>(triggers) * 9.40 * cfg.atk;
    } else if (st == Set::Scutum) {
        out.orbit_dmg = static_cast<double>(triggers) * 7.20 * cfg.atk;
        out.enemy_atk_red = static_cast<double>(triggers) * 0.18 * cfg.def_stat;
    } else {
        out.orbit_dmg = static_cast<double>(triggers) * 4.80 * cfg.atk;
        s.tentacle_pips += static_cast<uint32_t>(triggers) * 3;
    }

    if (bd) {
        bd->card = card_id;
        bd->slot = triggers;
        bd->orbit_mv = (st == Set::Antares) ? 9.40 : (st == Set::Scutum ? 7.20 : 4.80);
        bd->orbit_atk = cfg.atk;
        bd->orbit_dmg = out.orbit_dmg;
        bd->orbit_atk_red = out.enemy_atk_red;
        bd->orbit_pips = (st == Set::Pleiades) ? static_cast<uint32_t>(triggers) * 3 : 0;
    }

    if (triggers == 3) {
        resolve_stars_surge(s, cfg, out, bd);
        end_turn(s, out);
    }
    return out;
}

void resolve_stars_surge(GameState& s, const Config& cfg, StepResult& out, StepBreakdown* bd) {
    if (s.orbit_len != 3) throw std::runtime_error("Orbit must have 3 cards for Stars Surge");

    uint8_t b_mask = 0;
    uint8_t n_A = 0, n_S = 0, n_P = 0;
    for (int i = 0; i < 3; ++i) {
        uint8_t cid = s.orbit_cards[i];
        uint8_t b_idx = cid % 5; // 0..4
        b_mask |= static_cast<uint8_t>(1u << b_idx);
        Set st = card_set(cid);
        if (st == Set::Antares) ++n_A;
        else if (st == Set::Scutum) ++n_S;
        else ++n_P;
    }

    uint8_t b_bonus = 0, s_bonus = 0, b_kind = 0, s_kind = 0;
    int distinct_b = popcount5(b_mask);
    if (distinct_b == 1) {
        b_bonus = 6;
        b_kind = 2;
    } else if (distinct_b == 3 && is_circular_consecutive(b_mask)) {
        b_bonus = 3;
        b_kind = 1;
    }

    int distinct_s = (n_A > 0) + (n_S > 0) + (n_P > 0);
    if (distinct_s == 1) {
        s_bonus = 6;
        s_kind = 2;
    } else if (distinct_s == 3) {
        s_bonus = 3;
        s_kind = 1;
    }

    const uint8_t hits = static_cast<uint8_t>(3 + b_bonus + s_bonus);
    out.stars_surge_hits = hits;
    out.is_forbidden = (hits == 15);

    double eff_atk = cfg.atk;
    double scaled_tent = 0.0;
    if (n_A == 3) {
        double base_tent = cfg.init_base_tentacle_dmg + 0.01 * cfg.def_stat * static_cast<double>(s.tentacle_pips);
        scaled_tent = base_tent * (1.0 + cfg.tentacle_dmg_bonus_pct);
        eff_atk += 3.0 * scaled_tent;
    }

    const double base_mv = 9.60 + 1.60 * static_cast<double>(n_A);
    const double buff_before = 0.02 * static_cast<double>(s.stars_surge_stacks);
    const double dmg_before = out.stars_surge_dmg;
    double ss_atk_red = 0.0, ss_shield = 0.0;
    uint32_t ss_pips = 0;

    for (uint8_t k = 0; k < hits; ++k) {
        if (n_P == 3) {
            ++s.stars_surge_stacks; // +2% applied immediately before hit k
        }
        double buff = 0.02 * static_cast<double>(s.stars_surge_stacks);
        double hit_mv = base_mv * (1.0 + buff);
        double hit_dmg = eff_atk * hit_mv;
        out.stars_surge_dmg += hit_dmg;
        if (bd && k < 15) {
            bd->hit_mv[k] = hit_mv;
            bd->hit_dmg[k] = hit_dmg;
        }

        if (n_S > 0) {
            double v = 0.06 * static_cast<double>(n_S) * cfg.def_stat;
            out.enemy_atk_red += v;
            ss_atk_red += v;
        }
        if (n_S == 3) {
            double v = 0.18 * cfg.def_stat;
            out.shield_gained += v;
            ss_shield += v;
        }
        if (n_P > 0) {
            s.tentacle_pips += n_P; // +0.01 * n_P * DEF
            ss_pips += n_P;
        }
    }

    if (bd) {
        bd->stars_surge = true;
        for (int i = 0; i < 3; ++i) bd->orbit_cards[i] = s.orbit_cards[i];
        bd->n_antares = n_A;
        bd->n_scutum = n_S;
        bd->n_pleiades = n_P;
        bd->brilliance_kind = b_kind;
        bd->set_kind = s_kind;
        bd->base_hits = 3;
        bd->brilliance_bonus = b_bonus;
        bd->set_bonus = s_bonus;
        bd->hits = hits;
        bd->base_mv = base_mv;
        bd->buff_before = buff_before;
        bd->buff_after = 0.02 * static_cast<double>(s.stars_surge_stacks);
        bd->eff_atk = eff_atk;
        bd->scaled_tentacle = scaled_tent;
        bd->ss_dmg = out.stars_surge_dmg - dmg_before;
        bd->ss_atk_red = ss_atk_red;
        bd->ss_shield = ss_shield;
        bd->ss_pips = ss_pips;
    }

    for (int i = 0; i < 3; ++i) {
        ++s.discard_hist[s.orbit_cards[i]];
    }
    s.orbit_len = 0;
}

void end_turn(GameState& s, StepResult& out) {
    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        s.discard_hist[c] += s.hand_ast[c];
        s.hand_ast[c] = 0;
    }
    uint32_t unplayed_runes = 0;
    for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
        unplayed_runes += s.hand_rune_5[r] + s.hand_rune_0[r];
        s.hand_rune_5[r] = 0;
        s.hand_rune_0[r] = 0;
    }
    gain_etched_memory(s, unplayed_runes);
    ++s.turn;
    s.asterisms_played_this_turn = 0;
    s.e2_used_this_turn = false;
    out.turn_ended = true;
}

void pay_rune(GameState& s, Rune r, uint8_t cost_tier) {
    uint8_t ri = static_cast<uint8_t>(r);
    if (cost_tier == 0) {
        if (s.hand_rune_0[ri] == 0) throw std::runtime_error("0-cost Rune not in hand: " + rune_to_str(r));
    } else if (cost_tier == 5) {
        if (s.hand_rune_5[ri] == 0) throw std::runtime_error("5-cost Rune not in hand: " + rune_to_str(r));
    } else {
        throw std::invalid_argument("cost_tier must be 0 or 5");
    }

    uint8_t eff_cost = get_effective_rune_cost(s, r, cost_tier);
    if (s.etched_memory < eff_cost) {
        throw std::runtime_error("Insufficient Etched Memory");
    }
    if (eff_cost < cost_tier) {
        s.e2_used_this_turn = true;
    }
    s.etched_memory -= eff_cost;
    if (cost_tier == 0) --s.hand_rune_0[ri];
    else --s.hand_rune_5[ri];
}

void apply_gleam(GameState& s) {
    std::array<uint8_t, NUM_CARD_TYPES> next{};
    for (int st = 0; st < NUM_SETS; ++st) {
        for (int b = 0; b < NUM_BRILLIANCE; ++b) {
            int nb = (b + 1) % NUM_BRILLIANCE;
            next[st * 5 + nb] = s.hand_ast[st * 5 + b];
        }
    }
    s.hand_ast = next;
}

void apply_dim(GameState& s) {
    std::array<uint8_t, NUM_CARD_TYPES> next{};
    for (int st = 0; st < NUM_SETS; ++st) {
        for (int b = 0; b < NUM_BRILLIANCE; ++b) {
            int nb = (b + 4) % NUM_BRILLIANCE;
            next[st * 5 + nb] = s.hand_ast[st * 5 + b];
        }
    }
    s.hand_ast = next;
}

void apply_alter_rng(GameState& s, std::mt19937_64& rng) {
    std::array<uint8_t, NUM_CARD_TYPES> next{};
    std::uniform_int_distribution<int> flip(0, 1);
    for (int st = 0; st < NUM_SETS; ++st) {
        int o1 = (st + 1) % 3;
        int o2 = (st + 2) % 3;
        for (int b = 0; b < NUM_BRILLIANCE; ++b) {
            uint8_t cnt = s.hand_ast[st * 5 + b];
            for (uint8_t k = 0; k < cnt; ++k) {
                int ns = (flip(rng) == 0) ? o1 : o2;
                ++next[ns * 5 + b];
            }
        }
    }
    s.hand_ast = next;
}


void apply_alter_manual(GameState& s, const std::array<uint8_t, NUM_CARD_TYPES>& new_hand_ast) {
    // Alter sends every Asterism in hand to a *different* Set and keeps its Brilliance (TX-1).
    // For the T cards of one Brilliance an outcome is reachable iff the totals match and no Set
    // ends up with more cards than the other two Sets held before:  new_s <= T - old_s.
    for (int b = 0; b < NUM_BRILLIANCE; ++b) {
        uint32_t total_old = 0, total_new = 0;
        for (int st = 0; st < NUM_SETS; ++st) {
            total_old += s.hand_ast[st * 5 + b];
            total_new += new_hand_ast[st * 5 + b];
        }
        if (total_old != total_new) {
            throw std::runtime_error("Alter manual outcome must preserve Brilliance counts");
        }
        for (int st = 0; st < NUM_SETS; ++st) {
            if (new_hand_ast[st * 5 + b] > total_old - s.hand_ast[st * 5 + b]) {
                throw std::runtime_error("Alter manual outcome keeps a card in its original Set (Brilliance " +
                                         std::to_string(b + 1) + ")");
            }
        }
    }
    s.hand_ast = new_hand_ast;
}

std::array<Rune, 3> sample_3_distinct_runes(std::mt19937_64& rng) {
    std::array<uint8_t, NUM_RUNE_TYPES> pool = {0, 1, 2, 3, 4, 5, 6};
    for (int i = 0; i < 3; ++i) {
        std::uniform_int_distribution<int> d(i, NUM_RUNE_TYPES - 1);
        std::swap(pool[i], pool[d(rng)]);
    }
    return {static_cast<Rune>(pool[0]), static_cast<Rune>(pool[1]), static_cast<Rune>(pool[2])};
}

std::array<Rune, 2> sample_2_distinct_runes(std::mt19937_64& rng) {
    std::array<uint8_t, NUM_RUNE_TYPES> pool = {0, 1, 2, 3, 4, 5, 6};
    for (int i = 0; i < 2; ++i) {
        std::uniform_int_distribution<int> d(i, NUM_RUNE_TYPES - 1);
        std::swap(pool[i], pool[d(rng)]);
    }
    return {static_cast<Rune>(pool[0]), static_cast<Rune>(pool[1])};
}

void apply_herald_choice(GameState& s, Rune chosen_rune) {
    ++s.hand_rune_0[static_cast<uint8_t>(chosen_rune)];
}

void apply_expand_manual(GameState& s, const std::array<Rune, 3>& runes) {
    for (Rune r : runes) {
        ++s.hand_rune_5[static_cast<uint8_t>(r)];
    }
}

uint32_t clear_for_recast_before_refill(GameState& s) {
    // 1. Discard Orbit Asterisms into discard_hist (NOT burned)
    for (uint8_t i = 0; i < s.orbit_len; ++i) {
        ++s.discard_hist[s.orbit_cards[i]];
    }
    s.orbit_len = 0;

    // 2. Discard remaining hand Asterisms
    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        s.discard_hist[c] += s.hand_ast[c];
        s.hand_ast[c] = 0;
    }

    // 3. Discard remaining hand Runes -> Aftershock (+1 EM each)
    uint32_t leftover_runes = 0;
    for (int r = 0; r < NUM_RUNE_TYPES; ++r) {
        leftover_runes += s.hand_rune_5[r] + s.hand_rune_0[r];
        s.hand_rune_5[r] = 0;
        s.hand_rune_0[r] = 0;
    }
    gain_etched_memory(s, leftover_runes);
    return leftover_runes;
}

void apply_recast_manual(GameState& s, const std::array<uint8_t, 4>& drawn_ast, Rune r0, Rune r1) {
    apply_manual_draw(s, {drawn_ast[0], drawn_ast[1], drawn_ast[2], drawn_ast[3]});
    ++s.hand_rune_5[static_cast<uint8_t>(r0)];
    ++s.hand_rune_5[static_cast<uint8_t>(r1)];
}

void play_rune_rng(GameState& s, Rune r, uint8_t cost_tier, std::mt19937_64& rng, int herald_pick_idx) {
    pay_rune(s, r, cost_tier);
    switch (r) {
        case Rune::Alter:
            apply_alter_rng(s, rng);
            break;
        case Rune::Gleam:
            apply_gleam(s);
            break;
        case Rune::Dim:
            apply_dim(s);
            break;
        case Rune::Herald: {
            auto opts = sample_3_distinct_runes(rng);
            int idx = std::clamp(herald_pick_idx, 0, 2);
            apply_herald_choice(s, opts[idx]);
            break;
        }
        case Rune::Beckon:
            draw_asterisms(s, 2, rng);
            break;
        case Rune::Expand: {
            auto runes = sample_3_distinct_runes(rng);
            apply_expand_manual(s, runes);
            break;
        }
        case Rune::Recast: {
            clear_for_recast_before_refill(s);
            draw_asterisms(s, 4, rng);
            auto runes = sample_2_distinct_runes(rng);
            ++s.hand_rune_5[static_cast<uint8_t>(runes[0])];
            ++s.hand_rune_5[static_cast<uint8_t>(runes[1])];
            break;
        }
    }
}

} // namespace gtulu