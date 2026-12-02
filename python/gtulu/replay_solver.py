from __future__ import annotations

import argparse
import gtulu as g
from gtulu.config import VALUE_MODEL_PATH, make_objective


def solve_fixed_seed(
    seed: int = 42,
    initial_em: int = 25,
    has_e2: bool = True,
    base_tent: float = 0.0,
    tent_pct: float = 0.0,
    mode: str = "dmg",
    time_limit_ms: int = 800,
    priority: str = "below_normal",
) -> dict:
    g.set_process_priority(priority)
    cfg = g.Config()
    cfg.initial_etched_memory = initial_em
    cfg.has_mirror = (initial_em > 50)
    cfg.has_e2 = has_e2
    cfg.init_base_tentacle_dmg = base_tent
    cfg.tentacle_dmg_bonus_pct = tent_pct

    obj = make_objective(mode)
    vn = g.ValueNetEvaluator()
    if VALUE_MODEL_PATH.exists():
        vn.load_binary(str(VALUE_MODEL_PATH))

    opts = g.SearchOptions()
    opts.time_limit_ms = time_limit_ms
    opts.max_pass = 3
    opts.recast_root_samples = 64
    opts.process_priority = priority

    res = g.simulate_games_batch(
        num_games=1,
        configs=[cfg],
        obj=obj,
        opts=opts,
        evaluator=vn,
        policy="solver",
        num_threads=1,
        seed=seed,
        collect_snapshots=False,
    )
    gs = res.games[0]
    return {
        "seed": seed,
        "total_dmg": gs.total_dmg,
        "total_hits": gs.total_hits,
        "forbidden_count": gs.forbidden_count,
        "pleiades_turns": gs.pleiades_turns,
        "antares_turns": gs.antares_turns,
        "scutum_turns": gs.scutum_turns,
        "mixed_turns": gs.mixed_turns,
        "final_em": gs.final_em,
        "final_buff_pct": gs.final_stacks * 2,
        "elapsed_ms": res.elapsed_ms,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="GTulu Fixed-Seed Replay Solver")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--em", type=int, default=25)
    p.add_argument("--e2", action="store_true")
    p.add_argument("--base-tent", type=float, default=0.0)
    p.add_argument("--tent-pct", type=float, default=0.0)
    p.add_argument("--mode", default="dmg", choices=["dmg", "hits", "balanced"])
    p.add_argument("--ms", type=int, default=800)
    args = p.parse_args()

    out = solve_fixed_seed(
        seed=args.seed,
        initial_em=args.em,
        has_e2=args.e2,
        base_tent=args.base_tent,
        tent_pct=args.tent_pct,
        mode=args.mode,
        time_limit_ms=args.ms,
    )
    print(
        f"[Replay seed={out['seed']}] 6T DMG: {out['total_dmg']:,.1f} | "
        f"Hits: {out['total_hits']} (15-hits: {out['forbidden_count']}) | "
        f"P/A/S/M turns: {out['pleiades_turns']}/{out['antares_turns']}/{out['scutum_turns']}/{out['mixed_turns']} | "
        f"Final EM: {out['final_em']}, Buff: +{out['final_buff_pct']}% ({out['elapsed_ms']:.0f}ms)"
    )


if __name__ == "__main__":
    main()