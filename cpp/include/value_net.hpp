#pragma once

#include "evaluator.hpp"
#include "state.hpp"

#include <array>
#include <cstdint>
#include <string>

namespace gtulu {

inline constexpr int VN_IN_DIM = 32;
inline constexpr int VN_H1_DIM = 64;
inline constexpr int VN_H2_DIM = 64;
inline constexpr int VN_OUT_DIM = 4;

struct TinyMLP {
    std::array<float, VN_IN_DIM * VN_H1_DIM> w1{};
    std::array<float, VN_H1_DIM> b1{};
    std::array<float, VN_H1_DIM * VN_H2_DIM> w2{};
    std::array<float, VN_H2_DIM> b2{};
    std::array<float, VN_H2_DIM * VN_OUT_DIM> w3{};
    std::array<float, VN_OUT_DIM> b3{};

    std::array<float, VN_OUT_DIM> forward(const std::array<float, VN_IN_DIM>& x) const;
};

struct BoundaryFeatures {
    std::array<float, VN_IN_DIM> x{};
    EvalVec analytical_base{};
};

BoundaryFeatures extract_boundary_features(
    const GameState& s,
    const Config& cfg,
    const ObjectiveSpec& obj
);

class ValueNetEvaluator final : public TurnBoundaryEvaluator {
public:
    ValueNetEvaluator() = default;

    bool load_binary(const std::string& path);
    bool save_binary(const std::string& path) const;

    void set_turn_net(int turn_1_to_6, const TinyMLP& net);
    bool has_turn_net(int turn_1_to_6) const;
    void clear();

    EvalVec evaluate_boundary(const GameState& s, const Config& cfg, const ObjectiveSpec& obj) const override;

private:
    AnalyticalEvaluator analytical_;
    std::array<TinyMLP, 6> nets_{};
    std::array<bool, 6> active_{};
};

} // namespace gtulu