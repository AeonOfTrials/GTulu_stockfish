from __future__ import annotations

import argparse
import statistics
import gtulu as g
from gtulu.config import VALUE_MODEL_PATH, make_objective


def benchmark_policies(
    num_games: int = 50,
    initial_em: int = 25,
    has_e2: bool = True,
    base_tent: float = 0.0,
    tent_pct: float = 0.0,
    mode: str = "dmg",
    threads: int = 2,
    priority: str = "below_normal",
) -> None:
    g.set_process_priority(priority)
    cfg = g.Config()
    cfg.initial_etched_memory = initial_em
    cfg.has_mirror = (initial_em > 50)
    cfg.has_e2 = has_e2
    cfg.init_base_tentacle_dmg = base_tent
    cfg.tentacle_dmg_bonus_pct = tent_pct

    obj = make_objective(mode)
    opts = g.SearchOptions()
    opts.max_pass = 2
    opts.time_limit_ms = 120
    opts.recast_root_samples = 24
    opts.recast_deep_samples = 8
    opts.process_priority = priority

    vn = g.ValueNetEvaluator()
    has_trained = VALUE_MODEL_PATH.exists() and vn.load_binary(str(VALUE_MODEL_PATH))

    runs = [("greedy", None)]
    runs.append(("analytical", None))
    if has_trained:
        runs.append(("value_net", vn))

    for label, ev in runs:
        policy = "greedy" if label == "greedy" else "solver"
        res = g.simulate_games_batch(
            num_games=num_games,
            configs=[cfg],
            obj=obj,
            opts=opts,
            evaluator=ev,
            policy=policy,
            num_threads=threads,
            seed=2026,
            collect_snapshots=False,
        )
        dmgs = [x.total_dmg for x in res.games]
        hits = [x.total_hits for x in res.games]
        forb = [x.forbidden_count for x in res.games]
        pl_t = [x.pleiades_turns for x in res.games]
        an_t = [x.antares_turns for x in res.games]
        print(
            f"[{label:10s}] n={num_games} ({res.elapsed_ms/1000:.1f}s) | "
            f"Mean 6T DMG: {statistics.mean(dmgs):,.0f} (Median: {statistics.median(dmgs):,.0f}) | "
            f"Mean Hits: {statistics.mean(hits):.1f} ({statistics.mean(hits)/6:.2f}/turn) | "
            f"15-Hit/game: {statistics.mean(forb):.2f} | "
            f"PleiadesT: {statistics.mean(pl_t):.2f}, AntaresT: {statistics.mean(an_t):.2f}"
        )


def main() -> None:
    p = argparse.ArgumentParser(description="GTulu 6-Turn Batch Simulator")
    p.add_argument("--games", type=int, default=40)
    p.add_argument("--em", type=int, default=25)
    p.add_argument("--e2", action="store_true")
    p.add_argument("--base-tent", type=float, default=0.0)
    p.add_argument("--tent-pct", type=float, default=0.0)
    p.add_argument("--mode", default="dmg", choices=["dmg", "hits", "balanced"])
    p.add_argument("--threads", type=int, default=2)
    args = p.parse_args()

    benchmark_policies(
        num_games=args.games,
        initial_em=args.em,
        has_e2=args.e2,
        base_tent=args.base_tent,
        tent_pct=args.tent_pct,
        mode=args.mode,
        threads=args.threads,
    )


if __name__ == "__main__":
    main()