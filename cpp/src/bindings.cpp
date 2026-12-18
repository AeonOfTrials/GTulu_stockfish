#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include "evaluator.hpp"
#include "rules.hpp"
#include "search.hpp"
#include "state.hpp"
#include "trainer.hpp"
#include "value_net.hpp"
#include "win_throttle.hpp"

namespace py = pybind11;
using namespace gtulu;

PYBIND11_MODULE(gtulu_cpp, m) {
    m.doc() = "GTulu Special Form C++20 core engine + Expectimax + Offline Trainer";

    py::enum_<Set>(m, "Set")
        .value("Antares", Set::Antares)
        .value("Scutum", Set::Scutum)
        .value("Pleiades", Set::Pleiades);

    py::enum_<Rune>(m, "Rune")
        .value("Alter", Rune::Alter)
        .value("Gleam", Rune::Gleam)
        .value("Dim", Rune::Dim)
        .value("Herald", Rune::Herald)
        .value("Beckon", Rune::Beckon)
        .value("Expand", Rune::Expand)
        .value("Recast", Rune::Recast);

    py::class_<Config>(m, "Config")
        .def(py::init<>())
        .def_readwrite("atk", &Config::atk)
        .def_readwrite("def_stat", &Config::def_stat)
        .def_readwrite("init_base_tentacle_dmg", &Config::init_base_tentacle_dmg)
        .def_readwrite("tentacle_dmg_bonus_pct", &Config::tentacle_dmg_bonus_pct)
        .def_readwrite("initial_etched_memory", &Config::initial_etched_memory)
        .def_readwrite("has_mirror", &Config::has_mirror)
        .def_readwrite("has_e2", &Config::has_e2)
        .def("resolved_max_em", &Config::resolved_max_em)
        .def("tau_from_pips", &Config::tau_from_pips)
        .def("delta_per_pip", &Config::delta_per_pip);

    py::class_<StepResult>(m, "StepResult")
        .def(py::init<>())
        .def_readonly("orbit_dmg", &StepResult::orbit_dmg)
        .def_readonly("stars_surge_dmg", &StepResult::stars_surge_dmg)
        .def_readonly("enemy_atk_red", &StepResult::enemy_atk_red)
        .def_readonly("shield_gained", &StepResult::shield_gained)
        .def_readonly("stars_surge_hits", &StepResult::stars_surge_hits)
        .def_readonly("is_forbidden", &StepResult::is_forbidden)
        .def_readonly("turn_ended", &StepResult::turn_ended)
        .def("total_dmg", &StepResult::total_dmg);

    py::class_<GameState>(m, "GameState")
        .def(py::init<>())
        .def_readwrite("turn", &GameState::turn)
        .def_readwrite("etched_memory", &GameState::etched_memory)
        .def_readwrite("max_etched_memory", &GameState::max_etched_memory)
        .def_readwrite("asterisms_played_this_turn", &GameState::asterisms_played_this_turn)
        .def_readwrite("has_e2", &GameState::has_e2)
        .def_readwrite("e2_used_this_turn", &GameState::e2_used_this_turn)
        .def_readwrite("stars_surge_stacks", &GameState::stars_surge_stacks)
        .def_readwrite("tentacle_pips", &GameState::tentacle_pips)
        .def_readwrite("draw_hist", &GameState::draw_hist)
        .def_readwrite("discard_hist", &GameState::discard_hist)
        .def_readwrite("hand_ast", &GameState::hand_ast)
        .def_readwrite("hand_rune_5", &GameState::hand_rune_5)
        .def_readwrite("hand_rune_0", &GameState::hand_rune_0)
        .def_readwrite("orbit_len", &GameState::orbit_len)
        .def_readwrite("orbit_cards", &GameState::orbit_cards)
        .def("total_draw", &GameState::total_draw)
        .def("total_discard", &GameState::total_discard)
        .def("total_hand_asterisms", &GameState::total_hand_asterisms)
        .def("total_hand_runes", &GameState::total_hand_runes)
        .def("total_asterisms_conserved", &GameState::total_asterisms_conserved)
        .def("zobrist_hash", [](const GameState& s) { return zobrist().hash(s); })
        .def("__eq__", [](const GameState& a, const GameState& b) { return a == b; })
        .def("copy", [](const GameState& s) { return s; });

    py::class_<ObjectiveSpec>(m, "ObjectiveSpec")
        .def(py::init<>())
        .def_readwrite("w_dmg", &ObjectiveSpec::w_dmg)
        .def_readwrite("w_hits", &ObjectiveSpec::w_hits)
        .def_readwrite("w_shield", &ObjectiveSpec::w_shield)
        .def_readwrite("w_atk_red", &ObjectiveSpec::w_atk_red)
        .def_readwrite("horizon_turns", &ObjectiveSpec::horizon_turns)
        .def_readwrite("single_turn_only", &ObjectiveSpec::single_turn_only)
        .def_readwrite("single_turn_em_bonus", &ObjectiveSpec::single_turn_em_bonus)
        .def_static("max_dmg", &ObjectiveSpec::max_dmg, py::arg("horizon") = 6)
        .def_static("max_hits", &ObjectiveSpec::max_hits, py::arg("horizon") = 6);

    py::class_<EvalVec>(m, "EvalVec")
        .def(py::init<>())
        .def_readonly("score", &EvalVec::score)
        .def_readonly("total_dmg", &EvalVec::total_dmg)
        .def_readonly("turn_dmg", &EvalVec::turn_dmg)
        .def_readonly("turn_hits", &EvalVec::turn_hits)
        .def_readonly("total_hits", &EvalVec::total_hits)
        .def_readonly("prob_15_hits", &EvalVec::prob_15_hits)
        .def_readonly("prob_12plus_hits", &EvalVec::prob_12plus_hits)
        .def_readonly("end_em", &EvalVec::end_em)
        .def_readonly("shield", &EvalVec::shield)
        .def_readonly("atk_red", &EvalVec::atk_red);

    py::enum_<ActionType>(m, "ActionType")
        .value("PlayAsterism", ActionType::PlayAsterism)
        .value("PlayRune5", ActionType::PlayRune5)
        .value("PlayRune0", ActionType::PlayRune0);

    py::class_<Action>(m, "Action")
        .def(py::init<>())
        .def_readwrite("type", &Action::type)
        .def_readwrite("param", &Action::param)
        .def("to_string", &Action::to_string);

    py::class_<StepBreakdown>(m, "StepBreakdown")
        .def(py::init<>())
        .def_readonly("card", &StepBreakdown::card)
        .def_readonly("slot", &StepBreakdown::slot)
        .def_readonly("orbit_mv", &StepBreakdown::orbit_mv)
        .def_readonly("orbit_atk", &StepBreakdown::orbit_atk)
        .def_readonly("orbit_dmg", &StepBreakdown::orbit_dmg)
        .def_readonly("orbit_atk_red", &StepBreakdown::orbit_atk_red)
        .def_readonly("orbit_pips", &StepBreakdown::orbit_pips)
        .def_readonly("stars_surge", &StepBreakdown::stars_surge)
        .def_readonly("orbit_cards", &StepBreakdown::orbit_cards)
        .def_readonly("n_antares", &StepBreakdown::n_antares)
        .def_readonly("n_scutum", &StepBreakdown::n_scutum)
        .def_readonly("n_pleiades", &StepBreakdown::n_pleiades)
        .def_readonly("brilliance_kind", &StepBreakdown::brilliance_kind)
        .def_readonly("set_kind", &StepBreakdown::set_kind)
        .def_readonly("base_hits", &StepBreakdown::base_hits)
        .def_readonly("brilliance_bonus", &StepBreakdown::brilliance_bonus)
        .def_readonly("set_bonus", &StepBreakdown::set_bonus)
        .def_readonly("hits", &StepBreakdown::hits)
        .def_readonly("base_mv", &StepBreakdown::base_mv)
        .def_readonly("buff_before", &StepBreakdown::buff_before)
        .def_readonly("buff_after", &StepBreakdown::buff_after)
        .def_readonly("eff_atk", &StepBreakdown::eff_atk)
        .def_readonly("scaled_tentacle", &StepBreakdown::scaled_tentacle)
        .def_readonly("ss_dmg", &StepBreakdown::ss_dmg)
        .def_readonly("ss_atk_red", &StepBreakdown::ss_atk_red)
        .def_readonly("ss_shield", &StepBreakdown::ss_shield)
        .def_readonly("ss_pips", &StepBreakdown::ss_pips)
        .def_readonly("hit_mv", &StepBreakdown::hit_mv)
        .def_readonly("hit_dmg", &StepBreakdown::hit_dmg);

    py::class_<PVStep>(m, "PVStep")
        .def(py::init<>())
        .def_readonly("action", &PVStep::action)
        .def_readonly("effective_cost", &PVStep::effective_cost)
        .def_readonly("e2_discount", &PVStep::e2_discount)
        .def_readonly("chance", &PVStep::chance)
        .def_readonly("ends_turn", &PVStep::ends_turn)
        .def_readonly("has_breakdown", &PVStep::has_breakdown)
        .def_readonly("breakdown", &PVStep::breakdown)
        .def_readonly("runes_left", &PVStep::runes_left)
        .def_readonly("aftershock", &PVStep::aftershock)
        .def_readonly("em_after", &PVStep::em_after)
        .def_readonly("buff_after", &PVStep::buff_after)
        .def_readonly("tentacle_after", &PVStep::tentacle_after);

    py::class_<ActionEval>(m, "ActionEval")
        .def_readonly("action", &ActionEval::action)
        .def_readonly("eval", &ActionEval::eval)
        .def_readonly("exact", &ActionEval::exact)
        .def_readonly("pv", &ActionEval::pv);

    py::class_<CancelToken>(m, "CancelToken")
        .def(py::init<>())
        .def("cancel", &CancelToken::cancel)
        .def("reset", &CancelToken::reset)
        .def("is_cancelled", &CancelToken::is_cancelled);

    py::class_<SearchOptions>(m, "SearchOptions")
        .def(py::init<>())
        .def_readwrite("time_limit_ms", &SearchOptions::time_limit_ms)
        .def_readwrite("max_pass", &SearchOptions::max_pass)
        .def_readwrite("tt_log2_size", &SearchOptions::tt_log2_size)
        .def_readwrite("recast_root_samples", &SearchOptions::recast_root_samples)
        .def_readwrite("recast_deep_samples", &SearchOptions::recast_deep_samples)
        .def_readwrite("beckon_exact_limit", &SearchOptions::beckon_exact_limit)
        .def_readwrite("seed", &SearchOptions::seed)
        .def_readwrite("process_priority", &SearchOptions::process_priority)
        .def_readwrite("want_pv", &SearchOptions::want_pv)
        .def_readwrite("pv_top_n", &SearchOptions::pv_top_n)
        .def_readwrite("pv_max_len", &SearchOptions::pv_max_len);

    py::class_<SearchResult>(m, "SearchResult")
        .def_readonly("ranked_actions", &SearchResult::ranked_actions)
        .def_readonly("nodes_visited", &SearchResult::nodes_visited)
        .def_readonly("tt_hits", &SearchResult::tt_hits)
        .def_readonly("elapsed_ms", &SearchResult::elapsed_ms)
        .def_readonly("completed_pass", &SearchResult::completed_pass)
        .def_readonly("exact_turn_solved", &SearchResult::exact_turn_solved)
        .def_readonly("cancelled", &SearchResult::cancelled);

    py::class_<TinyMLP>(m, "TinyMLP")
        .def(py::init<>())
        .def_readwrite("w1", &TinyMLP::w1)
        .def_readwrite("b1", &TinyMLP::b1)
        .def_readwrite("w2", &TinyMLP::w2)
        .def_readwrite("b2", &TinyMLP::b2)
        .def_readwrite("w3", &TinyMLP::w3)
        .def_readwrite("b3", &TinyMLP::b3)
        .def("forward", &TinyMLP::forward);

    py::class_<BoundaryFeatures>(m, "BoundaryFeatures")
        .def_readonly("x", &BoundaryFeatures::x)
        .def_readonly("analytical_base", &BoundaryFeatures::analytical_base);

    py::class_<ValueNetEvaluator>(m, "ValueNetEvaluator")
        .def(py::init<>())
        .def("load_binary", &ValueNetEvaluator::load_binary)
        .def("save_binary", &ValueNetEvaluator::save_binary)
        .def("set_turn_net", &ValueNetEvaluator::set_turn_net)
        .def("has_turn_net", &ValueNetEvaluator::has_turn_net)
        .def("clear", &ValueNetEvaluator::clear)
        .def("evaluate_boundary", &ValueNetEvaluator::evaluate_boundary);

    py::class_<ExpectimaxSolver>(m, "ExpectimaxSolver")
        .def(py::init<>())
        .def("set_value_net", [](ExpectimaxSolver& self, const ValueNetEvaluator* vn) {
            self.set_evaluator(vn);
        }, py::keep_alive<1, 2>())
        .def("clear_tt", &ExpectimaxSolver::clear_tt)
        .def("analyze", [](ExpectimaxSolver& self, const GameState& s, const Config& cfg,
                           const ObjectiveSpec& obj, const SearchOptions& opts, CancelToken* tok) {
            py::gil_scoped_release rel;
            return self.analyze(s, cfg, obj, opts, tok ? &tok->flag : nullptr);
        }, py::arg("state"), py::arg("cfg"), py::arg("obj"), py::arg("opts"), py::arg("cancel_token") = nullptr)
        .def("rank_herald_choices", [](ExpectimaxSolver& self, const GameState& s,
                                       const std::array<Rune, 3>& options, const Config& cfg,
                                       const ObjectiveSpec& obj, const SearchOptions& opts, CancelToken* tok) {
            py::gil_scoped_release rel;
            return self.rank_herald_choices(s, options, cfg, obj, opts, tok ? &tok->flag : nullptr);
        }, py::arg("state"), py::arg("options"), py::arg("cfg"), py::arg("obj"), py::arg("opts"), py::arg("cancel_token") = nullptr);

    py::class_<BoundarySnapshot>(m, "BoundarySnapshot")
        .def(py::init<>())
        .def_readwrite("state", &BoundarySnapshot::state)
        .def_readwrite("cfg", &BoundarySnapshot::cfg)
        .def_readwrite("obj", &BoundarySnapshot::obj);

    py::class_<SimGameStats>(m, "SimGameStats")
        .def_readonly("total_dmg", &SimGameStats::total_dmg)
        .def_readonly("total_shield", &SimGameStats::total_shield)
        .def_readonly("total_atk_red", &SimGameStats::total_atk_red)
        .def_readonly("total_hits", &SimGameStats::total_hits)
        .def_readonly("forbidden_count", &SimGameStats::forbidden_count)
        .def_readonly("pleiades_turns", &SimGameStats::pleiades_turns)
        .def_readonly("antares_turns", &SimGameStats::antares_turns)
        .def_readonly("scutum_turns", &SimGameStats::scutum_turns)
        .def_readonly("mixed_turns", &SimGameStats::mixed_turns)
        .def_readonly("final_em", &SimGameStats::final_em)
        .def_readonly("final_stacks", &SimGameStats::final_stacks)
        .def_readonly("final_pips", &SimGameStats::final_pips);

    py::class_<SimCampaignResult>(m, "SimCampaignResult")
        .def_readonly("games", &SimCampaignResult::games)
        .def_readonly("snapshots", &SimCampaignResult::snapshots)
        .def_readonly("elapsed_ms", &SimCampaignResult::elapsed_ms);

    py::class_<BellmanSample>(m, "BellmanSample")
        .def_readonly("features", &BellmanSample::features)
        .def_readonly("targets", &BellmanSample::targets)
        .def_readonly("true_total_dmg", &BellmanSample::true_total_dmg)
        .def_readonly("true_total_hits", &BellmanSample::true_total_hits);

    m.def("extract_boundary_features", &extract_boundary_features);

    m.def("simulate_games_batch", [](
        int num_games,
        const std::vector<Config>& configs,
        const ObjectiveSpec& obj,
        const SearchOptions& opts,
        const ValueNetEvaluator* vn,
        const std::string& policy,
        int num_threads,
        uint64_t seed,
        bool collect_snapshots,
        CancelToken* tok
    ) {
        py::gil_scoped_release rel;
        return simulate_games_batch(num_games, configs, obj, opts, vn, policy, num_threads, seed,
                                    collect_snapshots, tok ? &tok->flag : nullptr);
    }, py::arg("num_games"), py::arg("configs"), py::arg("obj"), py::arg("opts"),
       py::arg("evaluator") = nullptr, py::arg("policy") = "solver",
       py::arg("num_threads") = 1, py::arg("seed") = 42, py::arg("collect_snapshots") = false,
       py::arg("cancel_token") = nullptr);

    m.def("generate_bellman_targets", [](
        const std::vector<BoundarySnapshot>& batch,
        int draws_per_state,
        const SearchOptions& opts,
        const ValueNetEvaluator* vn,
        int num_threads,
        uint64_t seed,
        CancelToken* tok
    ) {
        py::gil_scoped_release rel;
        return generate_bellman_targets(batch, draws_per_state, opts, vn, num_threads, seed,
                                        tok ? &tok->flag : nullptr);
    }, py::arg("batch"), py::arg("draws_per_state"), py::arg("opts"),
       py::arg("evaluator") = nullptr, py::arg("num_threads") = 1, py::arg("seed") = 42,
       py::arg("cancel_token") = nullptr);

    m.def("engine_build_info", []() {
        py::dict d;
        d["version"] = "0.2.5";
        d["compile_date"] = __DATE__;
        d["compile_time"] = __TIME__;
        return d;
    });

    m.def("set_process_priority", &set_process_priority);
    m.def("card_to_str", &card_to_str);
    m.def("str_to_card", &str_to_card);
    m.def("rune_to_str", &rune_to_str);
    m.def("str_to_rune", &str_to_rune);

    m.def("create_initial_state", &create_initial_state);
    m.def("gain_etched_memory", &gain_etched_memory);
    m.def("get_effective_rune_cost", &get_effective_rune_cost);

    m.def("apply_manual_draw", &apply_manual_draw);
    m.def("start_turn_manual", &start_turn_manual);
    m.def("play_asterism", [](GameState& s, const Config& cfg, uint8_t card) { return play_asterism(s, cfg, card); });
    m.def("play_asterism_explained", [](GameState& s, const Config& cfg, uint8_t card) {
        StepBreakdown bd;
        StepResult r = play_asterism(s, cfg, card, &bd);
        return py::make_tuple(r, bd);
    });

    m.def("pay_rune", &pay_rune);
    m.def("apply_gleam", &apply_gleam);
    m.def("apply_dim", &apply_dim);
    m.def("apply_alter_manual", &apply_alter_manual);
    m.def("apply_herald_choice", &apply_herald_choice);
    m.def("apply_expand_manual", &apply_expand_manual);
    m.def("clear_for_recast_before_refill", &clear_for_recast_before_refill);
    m.def("apply_recast_manual", &apply_recast_manual);

    m.def("start_turn_rng", [](GameState& s, uint64_t seed) {
        std::mt19937_64 rng(seed);
        start_turn_rng(s, rng);
    });
    m.def("play_rune_rng", [](GameState& s, Rune r, uint8_t cost_tier, uint64_t seed, int herald_pick_idx) {
        std::mt19937_64 rng(seed);
        play_rune_rng(s, r, cost_tier, rng, herald_pick_idx);
    });
}