#include "value_net.hpp"

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <system_error>
#include <stdexcept>

namespace gtulu {

namespace {
constexpr uint32_t VN_MAGIC = 0x314E5654u; // "TVN1"
}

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

    // 0..5: remaining turns fraction + one-hot for rem_turns in 1..5
    x[0] = static_cast<float>(rem_turns) / 6.0f;
    if (rem_turns >= 1 && rem_turns <= 5) {
        x[rem_turns] = 1.0f; // indices 1..5
    }

    // 6..12: EM, cap, E2, Buff, tau, delta
    x[6] = static_cast<float>(s.etched_memory) / 65.0f;
    x[7] = (s.max_etched_memory == 65) ? 1.0f : 0.0f;
    x[8] = std::min(1.0f, (static_cast<float>(s.etched_memory) / std::max(1, rem_turns)) / 25.0f);
    x[9] = s.has_e2 ? 1.0f : 0.0f;
    x[10] = static_cast<float>(0.02 * static_cast<double>(s.stars_surge_stacks) / 2.0);
    x[11] = static_cast<float>(std::log1p(std::max(0.0, cfg.tau_from_pips(s.tentacle_pips))));
    x[12] = std::min(1.0f, static_cast<float>(cfg.delta_per_pip() * 50.0));

    // Deck histograms (draw + discard)
    uint32_t draw_sz = s.total_draw();
    uint32_t disc_sz = s.total_discard();
    std::array<float, NUM_CARD_TYPES> up{};
    std::array<float, NUM_CARD_TYPES> tot{};

    for (int c = 0; c < NUM_CARD_TYPES; ++c) {
        tot[c] = static_cast<float>(s.draw_hist[c] + s.discard_hist[c]);
    }

    if (draw_sz >= 4) {
        for (int c = 0; c < NUM_CARD_TYPES; ++c) {
            up[c] = 4.0f * static_cast<float>(s.draw_hist[c]) / static_cast<float>(draw_sz);
        }
    } else if (draw_sz + disc_sz > 0) {
        float need_after = static_cast<float>(4 - draw_sz);
        for (int c = 0; c < NUM_CARD_TYPES; ++c) {
            float from_disc = (disc_sz > 0)
                ? (need_after * static_cast<float>(s.discard_hist[c]) / static_cast<float>(disc_sz))
                : 0.0f;
            up[c] = static_cast<float>(s.draw_hist[c]) + from_disc;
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

    // 21..23: clustering (triple / pair / consecutive synergy in total deck)
    double tot_triples = 0.0;
    double tot_pairs = 0.0;
    double tot_consec = 0.0;
    for (int st = 0; st < 3; ++st) {
        for (int b = 0; b < 5; ++b) {
            double c = tot[st * 5 + b];
            if (c >= 3.0) tot_triples += c * (c - 1.0) * (c - 2.0) / 6.0;
            if (c >= 2.0) tot_pairs += c * (c - 1.0) / 2.0;
            double c1 = tot[st * 5 + ((b + 1) % 5)];
            double c2 = tot[st * 5 + ((b + 2) % 5)];
            tot_consec += c * c1 * c2;
        }
    }
    x[21] = static_cast<float>(std::min(2.0, tot_triples / 15.0));
    x[22] = static_cast<float>(std::min(2.0, tot_pairs / 45.0));
    x[23] = static_cast<float>(std::min(2.0, tot_consec / (15.0 * 27.0)));

    // 24..28: permanent Brilliance I..V balance
    for (int b = 0; b < 5; ++b) {
        float bs = tot[b] + tot[5 + b] + tot[10 + b];
        x[24 + b] = bs / tot_sum;
    }

    // 29..31: objective hints
    x[29] = (obj.w_hits > obj.w_dmg * 100.0) ? 1.0f : 0.0f;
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