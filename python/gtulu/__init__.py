import os
import shutil
from pathlib import Path

_DLL_HANDLES = []

if os.name == "nt":
    _candidates = [Path(__file__).resolve().parent]
    _gpp = shutil.which("g++")
    if _gpp:
        _candidates.append(Path(_gpp).resolve().parent)
    _candidates.append(Path.home() / "AppData/Local/Programs/CLion/bin/mingw/bin")
    _candidates.extend(Path("C:/Program Files/JetBrains").glob("CLion*/bin/mingw/bin"))
    for _dir in _candidates:
        if (_dir / "libwinpthread-1.dll").exists():
            _DLL_HANDLES.append(os.add_dll_directory(str(_dir)))
            break

from .gtulu_cpp import (
    Action,
    ActionEval,
    ActionType,
    BellmanSample,
    BoundaryFeatures,
    BoundarySnapshot,
    CancelToken,
    Config,
    EvalVec,
    ExpectimaxSolver,
    GameState,
    ObjectiveSpec,
    Rune,
    SearchOptions,
    SearchResult,
    Set,
    SimCampaignResult,
    SimGameStats,
    StepResult,
    TinyMLP,
    ValueNetEvaluator,
    apply_alter_manual,
    apply_dim,
    apply_expand_manual,
    apply_gleam,
    apply_herald_choice,
    apply_manual_draw,
    apply_recast_manual,
    card_to_str,
    clear_for_recast_before_refill,
    create_initial_state,
    engine_build_info,
    extract_boundary_features,
    gain_etched_memory,
    generate_bellman_targets,
    get_effective_rune_cost,
    pay_rune,
    play_asterism,
    play_rune_rng,
    rune_to_str,
    set_process_priority,
    simulate_games_batch,
    start_turn_manual,
    start_turn_rng,
    str_to_card,
    str_to_rune,
)

__all__ = [
    "Action",
    "ActionEval",
    "ActionType",
    "BellmanSample",
    "BoundaryFeatures",
    "BoundarySnapshot",
    "CancelToken",
    "Config",
    "EvalVec",
    "ExpectimaxSolver",
    "GameState",
    "ObjectiveSpec",
    "Rune",
    "SearchOptions",
    "SearchResult",
    "Set",
    "SimCampaignResult",
    "SimGameStats",
    "StepResult",
    "TinyMLP",
    "ValueNetEvaluator",
    "apply_alter_manual",
    "apply_dim",
    "apply_expand_manual",
    "apply_gleam",
    "apply_herald_choice",
    "apply_manual_draw",
    "apply_recast_manual",
    "card_to_str",
    "clear_for_recast_before_refill",
    "create_initial_state",
    "engine_build_info",
    "extract_boundary_features",
    "gain_etched_memory",
    "generate_bellman_targets",
    "get_effective_rune_cost",
    "pay_rune",
    "play_asterism",
    "play_rune_rng",
    "rune_to_str",
    "set_process_priority",
    "simulate_games_batch",
    "start_turn_manual",
    "start_turn_rng",
    "str_to_card",
    "str_to_rune",
]