#include "value_net.hpp"

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <system_error>

namespace gtulu {

namespace {
constexpr uint32_t VN_MAGIC = 0x324E5654u; // "TVN2" (v0.2.5+ draw-pile & Z5-invariant features)

double set_mono_prob(const std::array<float, NUM_CARD_TYPES>& pool, float total_cards, int st) {
    if (total_cards < 4.0f) return 0.10;
    double n = static_cast<double>(total_cards);
    double cs = 0.0;
    for (int b = 0; b < NUM_BRILLIANCE; ++b) {
        cs += static_cast<double>(pool[st * 5 + b]);
    }
    double denom = n * (n - 1.0) * (n - 2.0) * (n - 3.0) / 24.0;
    if (denom <= 0.0) return 0.10;
    double c3 = (cs >= 3.0) ? (cs * (cs - 1.0) * (cs - 2.0) / 6.0) * std::max(0.0, n - cs) : 0.0;
    double c4 = (cs >= 4.0) ? (cs * (cs - 1.0) * (cs - 2.0) * (cs - 3.0) / 24.0) : 0.0;
    return std::clamp((c3 + c4) / denom, 0.0, 1.0);
}

float set_z5_cluster(const std::array<float, NUM_CARD_TYPES>& pool, float scale, int st) {
    double same_triples = 0.0;
    double consec_triples = 0.0;
    for (int b = 0; b < NUM_BRILLIANCE; ++b) {
        double c0 = static_cast<double>(pool[st * 5 + b]) * scale;
        double c1 = static_cast<double>(pool[st * 5 + ((b + 1) % 5)]) * scale;
        double c2 = static_cast<double>(pool[st * 5 + ((b + 2) % 5)]) * scale;
        if (c0 >= 3.0) same_triples += c0 * (c0 - 1.0) * (c0 - 2.0) / 6.0;
        consec_triples += c0 * c1 * c2;
    }
    return static_cast<float>(std::min(2.0, (same_triples * 0.20) + (consec_triples / 135.0)));
}

} // namespace

std::array<float, VN_OUT_DIM> TinyMLP::forward(const std::array<float, VN_IN_DIM>& x) const {
    std::array<float, VN_H1_DIM> h1{};
    for (int j = 0; j < VN_H1_DIM; ++j) {
        float acc = b1[j];
        for (int i = 0; i < VN_IN_DIM; ++i) {
            acc += x[i] * w1[i * VN_H1_DIM + j];
        }
        h1[j] = (acc > 0.0f) ? acc : 0.0f;
    }

    std::array<float, VN_H2_DIM> h2{};
    for (int j = 0; j < VN_H2_DIM; ++j) {
        float acc = b2[j];
        for (int i = 0; i < VN_H1_DIM; ++i) {
            acc += h1[i] * w2[i * VN_H2_DIM + j];
        }
        h2[j] = (acc > 0.0f) ? acc : 0.0f;
    }

    std::array<float, VN_OUT_DIM> out{};
    for (int j = 0; j < VN_OUT_DIM; ++j) {
        float acc = b3[j];
        for (int i = 0; i < VN_H2_DIM; ++i) {
            acc += h2[i] * w3[i * VN_OUT_DIM + j];
        }
        out[j] = acc;
    }
    return out;
}

BoundaryFeatures extract_boundary_features(
    const GameState& s,
    const Config& cfg,
    const ObjectiveSpec& obj
) {
    BoundaryFeatures bf;
    AnalyticalEvaluator ae;
    bf.analytical_base = ae.evaluate_boundary(s, cfg, obj);

    auto& x = bf.x;
    const int max_t = std::clamp(static_cast<int>(obj.horizon_turns), 1, 6);
    const int rem_turns = std::clamp((max_t + 1) - static_cast<int>(s.turn), 0, 6);

    // 0: remaining turns fraction
    x[0] = static_cast<float>(rem_turns) / 6.0f;

    // 1..5: EM / E2 staircase affordability thresholds (next-turn Rune budget)
    const int em = static_cast<int>(s.etched_memory);
    const int first_thresh = s.has_e2 ? 3 : 5;
    const int second_thresh = s.has_e2 ? 8 : 10;
    const int third_thresh = s.has_e2 ? 13 : 15;
    float eff_runes_next = 0.0f;
    if (em >= first_thresh) {
        eff_runes_next = 1.0f + std::max(0.0f, static_cast<float>(em - (s.has_e2 ? 3.5 : 5.0)) / 5.0f);
    }
    x[1] = std::min(1.0f, eff_runes_next / 4.0f);
    x[2] = (em >= first_thresh) ? 1.0f : 0.0f;
    x[3] = (em >= second_thresh) ? 1.0f : 0.0f;
    x[4] = (em >= third_thresh) ? 1.0f : 0.0f;
    x[5] = (em >= 1 && em < first_thresh && rem_turns > 1) ? 1.0f : 0.0f;

    // 6..12: EM, cap, E2, Buff, tau, delta
    x[6] = static_cast<float>(s.etched_memory) / 65.0f;
    x[7] = (s.max_etched_memory == 65) ? 1.0f : 0.0f;
    x[8] = std::min(1.0f, (static_cast<float>(s.etched_memory) / std::max(1, rem_turns)) / 25.0f);
    x[9] = s.has_e2 ? 1.0f : 0.0f;
    x[10] = static_cast<float>(0.02 * static_cast<double>(s.stars_surge_stacks) / 2.0);
    x[11] = static_cast<float>(std::log1p(std::max(0.0, cfg.tau_from_pips(s.tentacle_pips))));
    x[12] = std::min(1.0f, static_cast<float>(cfg.delta_per_pip() * 50.0));

    // Deck histograms (next-turn draw pool vs total remaining deck)
    const uint32_t draw_sz = s.total_draw();
    const uint32_t disc_sz = s.total_discard();
    std::array<float, NUM_CARD_TYPES> up{};
    std::array<float, NUM_CARD_TYPES> next_pool{};
    std::array<float, NUM_CARD_TYPES> tot{};
    float next_total = 0.0f;

    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        tot[c] = static_cast<float>(s.draw_hist[c] + s.discard_hist[c]);
    }

    if (draw_sz >= 4) {
        for (int c = 0; c < NUM_CARD_TYPES; ++c) {
            next_pool[c] = static_cast<float>(s.draw_hist[c]);
            up[c] = 4.0f * next_pool[c] / static_cast<float>(draw_sz);
            next_total += next_pool[c];
        }
    } else if (draw_sz + disc_sz > 0) {
        const float need_after = static_cast<float>(4 - draw_sz);
        for (int c = 0; c < NUM_CARD_TYPES; ++c) {
            const float from_disc = (disc_sz > 0)
                ? (need_after * static_cast<float>(s.discard_hist[c]) / static_cast<float>(disc_sz))
                : 0.0f;
            up[c] = static_cast<float>(s.draw_hist[c]) + from_disc;
            next_pool[c] = tot[c];
            next_total += next_pool[c];
        }
    }

    // 13..14: draw size & imminent reshuffle
    x[13] = static_cast<float>(draw_sz) / 45.0f;
    x[14] = (draw_sz < 4) ? 1.0f : 0.0f;

    // 15..20: upcoming set proportions & total deck set proportions
    float up_sum = 0.0f, tot_sum = 0.0f;
    std::array<float, 3> up_set{}, tot_set{};
    for (int st = 0; st < 3; ++st) {
        for (int b = 0; b < 5; ++b) {
            up_set[st] += up[st * 5 + b];
            tot_set[st] += tot[st * 5 + b];
        }
        up_sum += up_set[st];
        tot_sum += tot_set[st];
    }
    up_sum = std::max(1.0f, up_sum);
    tot_sum = std::max(1.0f, tot_sum);
    x[15] = up_set[0] / up_sum;
    x[16] = up_set[1] / up_sum;
    x[17] = up_set[2] / up_sum;
    x[18] = tot_set[0] / tot_sum;
    x[19] = tot_set[1] / tot_sum;
    x[20] = tot_set[2] / tot_sum;

    // 21..26: Next-turn exact hypergeometric Set probabilities & Z5-invariant clustering in draw_hist
    x[21] = static_cast<float>(set_mono_prob(next_pool, next_total, 0));
    x[22] = static_cast<float>(set_mono_prob(next_pool, next_total, 2));
    x[23] = static_cast<float>(set_mono_prob(next_pool, next_total, 1));

    const float next_scale = (next_total > 0.0f) ? (45.0f / std::max(4.0f, next_total)) : 1.0f;
    x[24] = set_z5_cluster(next_pool, next_scale, 0); // Antares next-turn Brilliance synergy
    x[25] = set_z5_cluster(next_pool, next_scale, 2); // Pleiades next-turn Brilliance synergy

    double next_cross_same = 0.0;
    double next_cross_consec = 0.0;
    for (int b = 0; b < 5; ++b) {
        const double b0 = static_cast<double>(next_pool[b] + next_pool[5 + b] + next_pool[10 + b]) * next_scale;
        const double b1 = static_cast<double>(next_pool[(b + 1) % 5] + next_pool[5 + (b + 1) % 5] + next_pool[10 + (b + 1) % 5]) * next_scale;
        const double b2 = static_cast<double>(next_pool[(b + 2) % 5] + next_pool[5 + (b + 2) % 5] + next_pool[10 + (b + 2) % 5]) * next_scale;
        if (b0 >= 3.0) next_cross_same += b0 * (b0 - 1.0) * (b0 - 2.0) / 6.0;
        next_cross_consec += b0 * b1 * b2;
    }
    x[26] = static_cast<float>(std::min(2.0, (next_cross_same / 420.0) + (next_cross_consec / 3645.0)));

    // 27..28: Total remaining deck Z5-invariant same-Brilliance & consecutive clustering
    double tot_triples = 0.0;
    double tot_consec = 0.0;
    const float tot_scale = 45.0f / tot_sum;
    for (int st = 0; st < 3; ++st) {
        for (int b = 0; b < 5; ++b) {
            const double c = static_cast<double>(tot[st * 5 + b]) * tot_scale;
            if (c >= 3.0) tot_triples += c * (c - 1.0) * (c - 2.0) / 6.0;
            const double c1 = static_cast<double>(tot[st * 5 + ((b + 1) % 5)]) * tot_scale;
            const double c2 = static_cast<double>(tot[st * 5 + ((b + 2) % 5)]) * tot_scale;
            tot_consec += c * c1 * c2;
        }
    }
    x[27] = static_cast<float>(std::min(2.0, tot_triples / 15.0));
    x[28] = static_cast<float>(std::min(2.0, tot_consec / (15.0 * 27.0)));

    // 29..31: continuous objective conditioning
    x[29] = static_cast<float>(std::min(1.0, std::log1p(std::max(0.0, obj.w_hits / std::max(1e-9, obj.w_dmg))) / 15.0));
    x[30] = (obj.w_shield > 0.0) ? 1.0f : 0.0f;
    x[31] = (obj.w_atk_red > 0.0) ? 1.0f : 0.0f;

    return bf;
}

void ValueNetEvaluator::set_turn_net(int turn_1_to_6, const TinyMLP& net) {
    if (turn_1_to_6 < 1 || turn_1_to_6 > 6) {
        throw std::invalid_argument("turn must be in 1..6");
    }
    nets_[turn_1_to_6 - 1] = net;
    active_[turn_1_to_6 - 1] = true;
}

bool ValueNetEvaluator::has_turn_net(int turn_1_to_6) const {
    if (turn_1_to_6 < 1 || turn_1_to_6 > 6) return false;
    return active_[turn_1_to_6 - 1];
}

void ValueNetEvaluator::clear() {
    active_.fill(false);
}

bool ValueNetEvaluator::save_binary(const std::string& path) const {
    // DATA-1: write `<path>.tmp` completely, keep the previous model as `<path>.bak`, then rename over `path`.
    // Any failure leaves the previous file untouched.
    namespace fs = std::filesystem;
    const fs::path final_path(path);
    const fs::path tmp_path(path + ".tmp");
    const fs::path bak_path(path + ".bak");
    std::error_code ec;

    {
        std::ofstream out(tmp_path, std::ios::binary | std::ios::trunc);
        if (!out) return false;
        uint32_t magic = VN_MAGIC;
        out.write(reinterpret_cast<const char*>(&magic), sizeof(magic));
        uint8_t mask = 0;
        for (int i = 0; i < 6; ++i) {
            if (active_[i]) mask |= static_cast<uint8_t>(1u << i);
        }
        out.write(reinterpret_cast<const char*>(&mask), sizeof(mask));
        for (int i = 0; i < 6; ++i) {
            if (!active_[i]) continue;
            const auto& n = nets_[i];
            out.write(reinterpret_cast<const char*>(n.w1.data()), sizeof(n.w1));
            out.write(reinterpret_cast<const char*>(n.b1.data()), sizeof(n.b1));
            out.write(reinterpret_cast<const char*>(n.w2.data()), sizeof(n.w2));
            out.write(reinterpret_cast<const char*>(n.b2.data()), sizeof(n.b2));
            out.write(reinterpret_cast<const char*>(n.w3.data()), sizeof(n.w3));
            out.write(reinterpret_cast<const char*>(n.b3.data()), sizeof(n.b3));
        }
        out.flush();
        if (!out) {
            out.close();
            fs::remove(tmp_path, ec);
            return false;
        }
    }  // closed before the rename (required on Windows)

    if (fs::exists(final_path, ec)) {
        ec.clear();
        fs::copy_file(final_path, bak_path, fs::copy_options::overwrite_existing, ec);  // best effort
    }
    ec.clear();
    fs::rename(tmp_path, final_path, ec);
    if (ec) {
        std::error_code ignore;
        fs::remove(tmp_path, ignore);
        return false;
    }
    return true;
}

bool ValueNetEvaluator::load_binary(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) return false;
    uint32_t magic = 0;
    in.read(reinterpret_cast<char*>(&magic), sizeof(magic));
    if (!in || magic != VN_MAGIC) return false;

    uint8_t mask = 0;
    in.read(reinterpret_cast<char*>(&mask), sizeof(mask));
    if (!in) return false;

    std::array<TinyMLP, 6> tmp_nets{};
    std::array<bool, 6> tmp_active{};
    for (int i = 0; i < 6; ++i) {
        if (((mask >> i) & 1u) == 0) continue;
        auto& n = tmp_nets[i];
        in.read(reinterpret_cast<char*>(n.w1.data()), sizeof(n.w1));
        in.read(reinterpret_cast<char*>(n.b1.data()), sizeof(n.b1));
        in.read(reinterpret_cast<char*>(n.w2.data()), sizeof(n.w2));
        in.read(reinterpret_cast<char*>(n.b2.data()), sizeof(n.b2));
        in.read(reinterpret_cast<char*>(n.w3.data()), sizeof(n.w3));
        in.read(reinterpret_cast<char*>(n.b3.data()), sizeof(n.b3));
        if (!in) return false;
        tmp_active[i] = true;
    }
    nets_ = tmp_nets;
    active_ = tmp_active;
    return true;
}

EvalVec ValueNetEvaluator::evaluate_boundary(
    const GameState& s,
    const Config& cfg,
    const ObjectiveSpec& obj
) const {
    const int max_t = std::clamp(static_cast<int>(obj.horizon_turns), 1, 6);
    if (obj.single_turn_only || static_cast<int>(s.turn) > max_t) {
        return analytical_.evaluate_boundary(s, cfg, obj);
    }

    const int rem_turns = (max_t + 1) - static_cast<int>(s.turn); // 1..6
    const int idx = std::clamp(6 - rem_turns, 0, 5);
    if (!active_[idx]) {
        return analytical_.evaluate_boundary(s, cfg, obj);
    }

    BoundaryFeatures bf = extract_boundary_features(s, cfg, obj);
    const EvalVec& base = bf.analytical_base;
    auto raw = nets_[idx].forward(bf.x);

    const double rem_turns_d = static_cast<double>(rem_turns);
    EvalVec v;
    v.end_em = static_cast<double>(s.etched_memory);

    double log_mult = std::clamp(static_cast<double>(raw[0]), -1.5, 1.5);
    v.total_dmg = base.total_dmg * std::exp(log_mult);
    v.total_hits = std::clamp(
        base.total_hits + static_cast<double>(raw[1]) * rem_turns_d,
        3.0 * rem_turns_d,
        15.0 * rem_turns_d
    );
    v.shield = std::max(0.0, base.shield + static_cast<double>(raw[2]) * cfg.def_stat);
    v.atk_red = std::max(0.0, base.atk_red + static_cast<double>(raw[3]) * cfg.def_stat);

    v.score = obj.w_dmg * v.total_dmg
            + obj.w_hits * v.total_hits
            + obj.w_shield * v.shield
            + obj.w_atk_red * v.atk_red;
    return v;
}

} // namespace gtulu