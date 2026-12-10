from __future__ import annotations

import argparse
import json
import os
import random
import signal
import statistics
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import gtulu as g
from gtulu.config import DATA_DIR, KNOWLEDGE_DB_PATH, VALUE_MODEL_PATH, KnowledgeCache, make_objective
from gtulu.fsutil import atomic_write, atomic_write_text

if os.name == "nt":
    import msvcrt

BENCHMARK_SEED = 2026
BENCHMARK_GAMES = 20


def parse_deadline(spec: str) -> datetime:
    s = spec.strip()
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y-%H:%M"):
        try:
            dt = datetime.strptime(s, fmt)
            if dt <= datetime.now():
                raise ValueError(
                    f"Deadline {dt:%d/%m/%Y %H:%M} is already in the past "
                    f"(now is {datetime.now():%d/%m/%Y %H:%M})."
                )
            return dt
        except ValueError as exc:
            if "in the past" in str(exc):
                raise
    raise ValueError(f"Invalid deadline format '{spec}'. Expected 'dd/mm/yyyy hh:mm', e.g. '03/12/2026 07:30'.")


def _write_status(status_file: Path | None, payload: dict) -> None:
    if status_file is None:
        return
    try:
        atomic_write_text(status_file, json.dumps(payload))
    except Exception:
        pass


def _read_control_cmd(control_file: Path | None, *, clear_stop: bool = False) -> str | None:
    if control_file is None or not control_file.exists():
        return None
    try:
        data = json.loads(control_file.read_text(encoding="utf-8"))
        cmd = data.get("cmd")
        if cmd:
            norm = str(cmd).strip().lower()
            if clear_stop or norm not in ("stop", "quit", "q"):
                atomic_write_text(control_file, "{}")
            return norm
    except Exception:
        pass
    return None


def _save_model(vn: g.ValueNetEvaluator, path: Path, attempts: int = 3) -> None:
    """ValueNetEvaluator.save_binary writes a temp file and renames it (the old model survives a failure).
    Retry a few times for transient locks (Windows antivirus), then raise instead of ignoring the result."""
    for i in range(attempts):
        if vn.save_binary(str(path)):
            return
        time.sleep(0.2 * (i + 1))
    raise RuntimeError(f"Could not save the ValueNet to {path} (the previous file was left untouched)")


def _init_mlp_params(seed: int = 42) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    return {
        "w1": (rng.normal(0.0, np.sqrt(2.0 / 32.0), size=(32, 64))).astype(np.float32),
        "b1": np.zeros(64, dtype=np.float32),
        "w2": (rng.normal(0.0, np.sqrt(2.0 / 64.0), size=(64, 64))).astype(np.float32),
        "b2": np.zeros(64, dtype=np.float32),
        "w3": np.zeros((64, 4), dtype=np.float32),
        "b3": np.zeros(4, dtype=np.float32),
    }


def _fit_mlp_adam(
    X: np.ndarray,
    Y: np.ndarray,
        epochs: int = 200,
    batch_size: int = 256,
    lr: float = 2e-3,
        l2: float = 2e-3,
        l2_head: float = 1e-2,
    seed: int = 42,
) -> tuple[g.TinyMLP, float]:
    params = _init_mlp_params(seed)
    keys = ["w1", "b1", "w2", "b2", "w3", "b3"]
    m = {k: np.zeros_like(params[k]) for k in keys}
    v = {k: np.zeros_like(params[k]) for k in keys}
    rng = np.random.default_rng(seed)
    n_total = X.shape[0]

    if n_total >= 40:
        perm0 = rng.permutation(n_total)
        n_val = max(8, int(0.15 * n_total))
        val_idx = perm0[:n_val]
        tr_idx = perm0[n_val:]
    else:
        tr_idx = np.arange(n_total)
        val_idx = tr_idx

    X_tr, Y_tr = X[tr_idx], Y[tr_idx]
    X_val, Y_val = X[val_idx], Y[val_idx]
    n_tr = X_tr.shape[0]
    head_w = np.array([10.0, 0.1, 0.05, 0.05], dtype=np.float32)

    best_val = float("inf")
    best_params = {k: params[k].copy() for k in keys}
    stale_epochs = 0
    step = 0

    def _loss_dmg_unbiased(pred_mat: np.ndarray, target_mat: np.ndarray) -> float:
        p0 = np.clip(pred_mat[:, 0], -1.5, 1.5)
        r0 = np.exp(target_mat[:, 0])
        err0 = np.exp(p0) - r0
        err_aux = np.clip(pred_mat[:, 1:] - target_mat[:, 1:], -2.5, 2.5)
        return float(np.mean(head_w[0] * (err0 * err0)) + np.mean((err_aux * err_aux) * head_w[1:]))

    for ep in range(epochs):
        cur_lr = lr * (0.1 + 0.9 * 0.5 * (1.0 + float(np.cos(np.pi * ep / max(1, epochs)))))
        perm = rng.permutation(n_tr)
        for start in range(0, n_tr, batch_size):
            idx = perm[start : start + batch_size]
            xb = X_tr[idx]
            yb = Y_tr[idx]
            bs = float(len(idx))

            z1 = xb @ params["w1"] + params["b1"]
            h1 = np.maximum(0.0, z1)
            z2 = h1 @ params["w2"] + params["b2"]
            h2 = np.maximum(0.0, z2)
            pred = h2 @ params["w3"] + params["b3"]

            p0 = np.clip(pred[:, 0], -1.5, 1.5)
            ep0 = np.exp(p0)
            r0 = np.exp(yb[:, 0])
            in_bounds = (pred[:, 0] >= -1.5) & (pred[:, 0] <= 1.5)
            g0 = np.where(in_bounds, np.clip(ep0 - r0, -1.0, 1.0) * ep0, np.clip(pred[:, 0] - yb[:, 0], -2.5, 2.5))

            d_pred = np.empty_like(pred)
            d_pred[:, 0] = (2.0 / bs) * head_w[0] * g0
            d_pred[:, 1:] = (2.0 / bs) * head_w[1:] * np.clip(pred[:, 1:] - yb[:, 1:], -2.5, 2.5)

            grads = {
                "w3": h2.T @ d_pred + l2_head * params["w3"],
                "b3": d_pred.sum(axis=0) + 0.1 * l2_head * params["b3"],
            }
            dh2 = d_pred @ params["w3"].T
            dz2 = dh2 * (z2 > 0.0)
            grads["w2"] = h1.T @ dz2 + l2 * params["w2"]
            grads["b2"] = dz2.sum(axis=0)
            dh1 = dz2 @ params["w2"].T
            dz1 = dh1 * (z1 > 0.0)
            grads["w1"] = xb.T @ dz1 + l2 * params["w1"]
            grads["b1"] = dz1.sum(axis=0)

            step += 1
            b1_corr = 1.0 - 0.9**step
            b2_corr = 1.0 - 0.999**step
            for k in keys:
                g_k = grads[k].astype(np.float32)
                m[k] = 0.9 * m[k] + 0.1 * g_k
                v[k] = 0.999 * v[k] + 0.001 * (g_k * g_k)
                m_hat = m[k] / b1_corr
                v_hat = v[k] / b2_corr
                params[k] -= cur_lr * m_hat / (np.sqrt(v_hat) + 1e-8)

        if (ep + 1) % 5 == 0 or ep == epochs - 1:
            vh1 = np.maximum(0.0, X_val @ params["w1"] + params["b1"])
            vh2 = np.maximum(0.0, vh1 @ params["w2"] + params["b2"])
            vpred = vh2 @ params["w3"] + params["b3"]
            val_loss = _loss_dmg_unbiased(vpred, Y_val)
            if val_loss < best_val - 1e-5:
                best_val = val_loss
                best_params = {k: params[k].copy() for k in keys}
                stale_epochs = 0
            else:
                stale_epochs += 5
                if stale_epochs >= 30 and ep >= 35:
                    break

    params = best_params
    h1 = np.maximum(0.0, X @ params["w1"] + params["b1"])
    h2 = np.maximum(0.0, h1 @ params["w2"] + params["b2"])
    pred_all = h2 @ params["w3"] + params["b3"]
    rmse_log = float(np.sqrt(np.mean((pred_all[:, 0] - Y[:, 0]) ** 2)))

    net = g.TinyMLP()
    net.w1 = params["w1"].ravel().tolist()
    net.b1 = params["b1"].ravel().tolist()
    net.w2 = params["w2"].ravel().tolist()
    net.b2 = params["b2"].ravel().tolist()
    net.w3 = params["w3"].ravel().tolist()
    net.b3 = params["b3"].ravel().tolist()
    return net, rmse_log


def _random_diverse_configs(count: int, seed: int = 123) -> list[g.Config]:
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        c = g.Config()
        c.atk = rng.choice([194.0, 220.0, 260.0, 320.0])
        c.def_stat = rng.choice([108.0, 125.0, 150.0])
        c.init_base_tentacle_dmg = rng.choice([0.0, 0.0, 0.0, 40.0, 100.0, 200.0])
        c.tentacle_dmg_bonus_pct = 0.0 if c.init_base_tentacle_dmg == 0.0 and rng.random() < 0.5 else rng.choice(
            [0.0, 0.25, 0.50, 1.0])
        c.has_mirror = rng.choice([False, True])
        max_em = 65 if c.has_mirror else 50
        c.initial_etched_memory = rng.randint(0, max_em)
        c.has_e2 = rng.choice([False, True])
        out.append(c)
    return out


def _merge_replay_buffer(ckpt_path: Path, X_new: np.ndarray, Y_new: np.ndarray, replay_cap: int = 8000) -> tuple[np.ndarray, np.ndarray]:
    if ckpt_path.exists():
        try:
            with np.load(ckpt_path) as old:
                X_all = np.concatenate([old["X"], X_new], axis=0)
                Y_all = np.concatenate([old["Y"], Y_new], axis=0)
        except Exception:
            X_all, Y_all = X_new, Y_new
    else:
        X_all, Y_all = X_new, Y_new

    if X_all.shape[0] > replay_cap:
        X_all = X_all[-replay_cap:]
        Y_all = Y_all[-replay_cap:]
    atomic_write(ckpt_path, lambda f: np.savez_compressed(f, X=X_all, Y=Y_all))
    return X_all, Y_all


def run_benchmark_snapshot(
    cache: KnowledgeCache,
    vn: g.ValueNetEvaluator | None,
    round_num: int,
    num_games: int = 24,
    threads: int = 2,
    priority: str = "below_normal",
    include_baselines: bool = False,
        seed: int = BENCHMARK_SEED,
        only_missing_baselines: bool = False,
        cancel_token: g.CancelToken | None = None,
) -> list[dict]:
    cfg = g.Config()
    cfg.initial_etched_memory = 25
    cfg.has_e2 = True
    obj = make_objective("dmg")
    opts = g.SearchOptions()
    opts.max_pass = 2
    opts.time_limit_ms = 250
    opts.recast_root_samples = 24
    opts.recast_deep_samples = 8
    opts.process_priority = priority

    targets = []
    if include_baselines:
        for lbl in ("greedy", "analytical"):
            if not only_missing_baselines or not cache.has_benchmark_baseline(lbl, num_games, seed):
                targets.append((lbl, None))
    if vn is not None:
        targets.append(("value_net", vn))

    summaries = []
    for label, ev in targets:
        if cancel_token is not None and cancel_token.is_cancelled():
            break
        policy = "greedy" if label == "greedy" else "solver"
        res = g.simulate_games_batch(
            num_games=num_games,
            configs=[cfg],
            obj=obj,
            opts=opts,
            evaluator=ev,
            policy=policy,
            num_threads=threads,
            seed=seed,
            collect_snapshots=False,
            cancel_token=cancel_token,
        )
        if cancel_token is not None and cancel_token.is_cancelled():
            break
        dmgs = sorted(x.total_dmg for x in res.games)
        hits = [x.total_hits for x in res.games]
        forb = [x.forbidden_count for x in res.games]
        p90 = dmgs[min(len(dmgs) - 1, int(0.9 * len(dmgs)))]
        mean_d = statistics.mean(dmgs)
        med_d = statistics.median(dmgs)
        mean_h = statistics.mean(hits)
        mean_f = statistics.mean(forb)
        mp = statistics.mean(x.pleiades_turns for x in res.games)
        ma = statistics.mean(x.antares_turns for x in res.games)
        ms = statistics.mean(x.scutum_turns for x in res.games)
        mm = statistics.mean(x.mixed_turns for x in res.games)
        cache.log_benchmark_run(
            round_num=round_num,
            label=label,
            num_games=num_games,
            cfg=cfg,
            mean_6t_dmg=mean_d,
            median_6t_dmg=med_d,
            p90_6t_dmg=p90,
            mean_hits=mean_h,
            forbidden_per_game=mean_f,
            mean_pleiades=mp,
            mean_antares=ma,
            mean_scutum=ms,
            mean_mixed=mm,
            eval_seed=seed,
        )
        summaries.append({"label": label, "mean_6t_dmg": mean_d, "mean_hits": mean_h, "forb": mean_f})
    return summaries


def run_backward_training(
    games_for_snapshots: int = 80,
    samples_per_turn: int = 250,
    draws_per_state: int = 6,
    sim_time_ms: int = 80,
    bell_time_ms: int = 200,
    threads: int = 2,
    priority: str = "below_normal",
    output_model: Path = VALUE_MODEL_PATH,
    ckpt_dir: Path = DATA_DIR,
    db_path: Path = KNOWLEDGE_DB_PATH,
    round_num: int = 1,
    replay_cap: int = 8000,
    seed: int = 42,
    verbose: bool = True,
    stop_checker=None,
    status_updater=None,
        cancel_token: g.CancelToken | None = None,
) -> g.ValueNetEvaluator:
    g.set_process_priority(priority)
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    output_model.parent.mkdir(parents=True, exist_ok=True)
    cache = KnowledgeCache(db_path)

    vn = g.ValueNetEvaluator()
    if output_model.exists():
        vn.load_binary(str(output_model))

    cfgs = _random_diverse_configs(max(32, games_for_snapshots), seed=seed)
    obj_dmg = make_objective("dmg")

    sim_opts = g.SearchOptions()
    sim_opts.max_pass = 1
    sim_opts.time_limit_ms = sim_time_ms
    sim_opts.process_priority = priority

    t_sim = time.perf_counter()
    if status_updater:
        status_updater(phase="simulating", round_num=round_num, turn=0)
    if verbose:
        print(
            f"[Offline R{round_num}] Simulating {games_for_snapshots} trajectories "
            f"(cap={sim_time_ms}ms, threads={threads}, priority={priority})...",
            flush=True,
        )
    sim_res = g.simulate_games_batch(
        num_games=games_for_snapshots,
        configs=cfgs,
        obj=obj_dmg,
        opts=sim_opts,
        evaluator=vn,
        policy="solver",
        num_threads=threads,
        seed=seed,
        collect_snapshots=True,
        cancel_token=cancel_token,
    )
    if (cancel_token is not None and cancel_token.is_cancelled()) or (stop_checker is not None and stop_checker()):
        if verbose:
            print(f"[Offline R{round_num}] Stop hit during trajectory simulation; exiting cleanly.", flush=True)
        return vn
    if verbose:
        print(
            f"[Offline R{round_num}] Trajectories done in {time.perf_counter() - t_sim:.2f}s | "
            f"snapshots={len(sim_res.snapshots)}",
            flush=True,
        )

    by_turn: dict[int, list[g.BoundarySnapshot]] = {t: [] for t in range(1, 7)}
    for snap in sim_res.snapshots:
        by_turn[int(snap.state.turn)].append(snap)

    bell_opts = g.SearchOptions()
    bell_opts.max_pass = 2
    bell_opts.time_limit_ms = bell_time_ms
    bell_opts.recast_root_samples = 24
    bell_opts.recast_deep_samples = 8
    bell_opts.process_priority = priority

    rng = random.Random(seed + 999)
    for t in range(6, 0, -1):
        if (cancel_token is not None and cancel_token.is_cancelled()) or (stop_checker is not None and stop_checker()):
            if verbose:
                print(f"[Offline R{round_num}] Deadline/stop hit before Turn {t}; saving progress cleanly.", flush=True)
            break

        if status_updater:
            status_updater(phase="backward_dp", round_num=round_num, turn=t)

        pool = by_turn[t]
        if not pool:
            continue

        # Turn 1 (rem=6) is never queried inside 1-6T search; keep a light batch to satisfy has_turn_net(1)
        target_samples = min(samples_per_turn, max(8, samples_per_turn // 8)) if t == 1 else samples_per_turn
        batch = pool[:]
        while len(batch) < target_samples:
            base_snap = rng.choice(pool)
            perturbed = g.BoundarySnapshot()
            st = base_snap.state.copy()
            st.etched_memory = rng.randint(0, int(st.max_etched_memory))
            perturbed.state = st
            perturbed.cfg = base_snap.cfg
            perturbed.obj = obj_dmg
            batch.append(perturbed)
        batch = batch[:target_samples]

        t0 = time.perf_counter()
        samples = g.generate_bellman_targets(
            batch=batch,
            draws_per_state=draws_per_state,
            opts=bell_opts,
            evaluator=vn,
            num_threads=threads,
            seed=seed + t * 101 + round_num * 997,
            cancel_token=cancel_token,
        )
        if cancel_token is not None and cancel_token.is_cancelled():
            if verbose:
                print(f"[Offline R{round_num}] Stop hit during Turn {t} Bellman generation; discarding partial turn.",
                      flush=True)
            break

        t_gen = time.perf_counter() - t0
        X_new = np.array([s.features for s in samples], dtype=np.float32)
        Y_new = np.array([s.targets for s in samples], dtype=np.float32)
        mean_true_dmg = float(np.mean([s.true_total_dmg for s in samples]))
        mean_true_hits = float(np.mean([s.true_total_hits for s in samples]))

        turn_cap = max(replay_cap, 12000) if t == 6 else min(replay_cap, max(target_samples * 5, 1500))
        X_all, Y_all = _merge_replay_buffer(ckpt_dir / f"ckpt_turn{t}.npz", X_new, Y_new, replay_cap=turn_cap)
        net, rmse_log = _fit_mlp_adam(X_all, Y_all, epochs=200, seed=seed + t + round_num)
        vn.set_turn_net(t, net)
        _save_model(vn, output_model)

        total_dt = time.perf_counter() - t0
        cache.log_training_round(
            round_num=round_num,
            turn=t,
            samples_count=int(X_all.shape[0]),
            draws_per_state=draws_per_state,
            mean_log_res=float(Y_new[:, 0].mean()),
            rmse_log=rmse_log,
            mean_true_dmg=mean_true_dmg,
            mean_true_hits=mean_true_hits,
            elapsed_sec=total_dt,
        )
        if verbose:
            print(
                f"[Offline R{round_num}] Turn {t}: +{len(samples)} (buf={X_all.shape[0]}) | "
                f"gen={t_gen:.1f}s | rmse={rmse_log:.4f} | mean_res={float(Y_new[:,0].mean()):+.3f}",
                flush=True,
            )

    return vn


def populate_opening_book(
    configs: list[g.Config] | None = None,
    hands_per_config: int = 20,
    time_limit_ms: int = 800,
    priority: str = "below_normal",
    db_path: Path = KNOWLEDGE_DB_PATH,
    model_path: Path = VALUE_MODEL_PATH,
    seed: int = 777,
    stop_checker=None,
        cancel_token: g.CancelToken | None = None,
) -> int:
    g.set_process_priority(priority)
    vn = g.ValueNetEvaluator()
    if model_path.exists():
        vn.load_binary(str(model_path))

    solver = g.ExpectimaxSolver()
    solver.set_value_net(vn)

    cache = KnowledgeCache(db_path)
    if configs is None:
        configs = []
        for em in (0, 15, 25, 40, 50, 60):
            for e2 in (False, True):
                c = g.Config()
                c.initial_etched_memory = em
                c.has_mirror = (em > 50)
                c.has_e2 = e2
                configs.append(c)

    opts = g.SearchOptions()
    opts.time_limit_ms = time_limit_ms
    opts.max_pass = 3
    opts.recast_root_samples = 64
    opts.process_priority = priority

    obj = make_objective("dmg")
    written = 0
    total = len(configs) * hands_per_config
    t0 = time.perf_counter()
    for idx, cfg in enumerate(configs):
        for h in range(hands_per_config):
            if (cancel_token is not None and cancel_token.is_cancelled()) or (
                    stop_checker is not None and stop_checker()):
                print(f"[OpeningBook] Stopped cleanly after {written} cached hands.", flush=True)
                return written
            s = g.create_initial_state(cfg)
            g.start_turn_rng(s, seed + idx * 10000 + h)
            res = solver.analyze(s, cfg, obj, opts, cancel_token)
            if res.cancelled or (cancel_token is not None and cancel_token.is_cancelled()):
                print(f"[OpeningBook] Stopped cleanly after {written} cached hands.", flush=True)
                return written
            cache.store(s, cfg, obj, res)
            written += 1
            if written % 40 == 0 or written == total:
                print(
                    f"[OpeningBook] {written}/{total} cached ({time.perf_counter() - t0:.1f}s)",
                    flush=True,
                )
    return written


def cooling_break_loop(
    duration_sec: float,
    deadline_dt: datetime | None = None,
    control_file: Path | None = None,
    status_updater=None,
) -> str:
    if duration_sec <= 0:
        return "resume"

    is_tty = sys.stdin is not None and sys.stdin.isatty()
    start_m = time.monotonic()
    end_m = start_m + duration_sec
    last_print = -999.0
    buf = ""

    print(
        f"\n[Break] Taking a {duration_sec/60.0:.1f}-min thermal/idle break. "
        + ("Type 'stop' + Enter (or 'q') to save & quit early, or 'skip' to resume now." if is_tty else "Waiting..."),
        flush=True,
    )

    while True:
        now_m = time.monotonic()
        if deadline_dt is not None and datetime.now() >= deadline_dt:
            print("[Break] Reached final deadline during break. Closing cleanly.", flush=True)
            return "stop"
        if now_m >= end_m:
            print("[Break] Break finished — resuming offline mapping!", flush=True)
            return "resume"

        cmd_ipc = _read_control_cmd(control_file)
        if cmd_ipc in ("stop", "quit", "q"):
            print("[Break] Early stop requested via Hub UI. Shutting down safely.", flush=True)
            return "stop"
        if cmd_ipc in ("skip", "skip_break", "resume"):
            print("[Break] Skip break requested via Hub UI — resuming now!", flush=True)
            return "resume"

        rem = int(end_m - now_m)
        if status_updater and (now_m - last_print >= 1.0 or last_print < 0):
            status_updater(phase="breaking", break_remaining_sec=rem)
        if now_m - last_print >= 30.0:
            mins, secs = divmod(rem, 60)
            print(f"[Break] {mins:02d}:{secs:02d} remaining...", flush=True)
            last_print = now_m

        if is_tty and os.name == "nt":
            while msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch == "\x03":
                    return "stop"
                if ch in ("\r", "\n"):
                    cmd = buf.strip().lower()
                    print("", flush=True)
                    buf = ""
                    if cmd in ("q", "quit", "stop", "exit"):
                        print("[Break] Early stop requested. Shutting down safely.", flush=True)
                        return "stop"
                    if cmd in ("s", "skip", "go", "resume"):
                        print("[Break] Skipping remaining break — resuming now!", flush=True)
                        return "resume"
                elif ch == "\x08":
                    if buf:
                        buf = buf[:-1]
                        print("\b \b", end="", flush=True)
                else:
                    buf += ch
                    print(ch, end="", flush=True)

        time.sleep(0.25)


def run_overnight_campaign(
    until: str | None = None,
    games_per_round: int = 80,
    samples_per_turn: int = 240,
    draws_per_state: int = 6,
    opening_hands_per_round: int = 15,
    sim_time_ms: int = 80,
    bell_time_ms: int = 200,
    opening_time_ms: int = 600,
    threads: int | None = None,
    priority: str | None = None,
    break_every_min: float = 60.0,
    break_duration_min: float = 5.0,
    db_path: Path = KNOWLEDGE_DB_PATH,
    model_path: Path = VALUE_MODEL_PATH,
    ckpt_dir: Path = DATA_DIR,
    control_file: Path | None = None,
    status_file: Path | None = None,
) -> int:
    deadline_dt = parse_deadline(until) if until else None

    if threads is None:
        resolved_threads = (os.cpu_count() or 4) if deadline_dt is not None else 2
    else:
        resolved_threads = max(1, threads)

    if priority is None:
        resolved_priority = "normal" if deadline_dt is not None else "below_normal"
    else:
        resolved_priority = priority

    g.set_process_priority(resolved_priority)
    cache = KnowledgeCache(db_path)
    summary = cache.get_analytics_summary(model_path)
    round_num = int(summary["counts"]["max_round"])

    stop_requested = False
    cancel_token = g.CancelToken()
    watcher_done = threading.Event()

    def _sigint_handler(_sig, _frame):
        nonlocal stop_requested
        stop_requested = True
        cancel_token.cancel()
        print("\n[Signal] Graceful stop requested — cancelling active solver batch...", flush=True)

    is_main = threading.current_thread() is threading.main_thread()
    prev_handler = signal.getsignal(signal.SIGINT) if is_main else None
    if is_main:
        try:
            signal.signal(signal.SIGINT, _sigint_handler)
        except Exception:
            pass

    def should_stop() -> bool:
        nonlocal stop_requested
        if stop_requested or cancel_token.is_cancelled():
            stop_requested = True
            return True
        if _read_control_cmd(control_file) in ("stop", "quit", "q"):
            stop_requested = True
            cancel_token.cancel()
            return True
        if deadline_dt is not None and datetime.now() >= deadline_dt:
            cancel_token.cancel()
            return True
        return False

    def _watch_stop() -> None:
        while not watcher_done.wait(0.25):
            if should_stop():
                break

    watcher = threading.Thread(target=_watch_stop, daemon=True)
    watcher.start()

    def update_status(**kw) -> None:
        payload = {
            "state": "active",
            "threads": resolved_threads,
            "priority": resolved_priority,
            "deadline": deadline_dt.strftime("%d/%m/%Y %H:%M") if deadline_dt else None,
            "round": round_num,
            "ts": datetime.now().isoformat(timespec="seconds"),
        }
        payload.update(kw)
        _write_status(status_file, payload)

    print(
        f"[Campaign] Starting | threads={resolved_threads} | priority={resolved_priority} | "
        + (f"deadline={deadline_dt:%d/%m/%Y %H:%M}" if deadline_dt else "single-round mode")
        + f" | break={break_duration_min:.1f}m every {break_every_min:.1f}m",
        flush=True,
    )

    last_break_m = time.monotonic()
    rounds_completed = 0

    try:
        while not should_stop():
            round_num += 1
            seed = 1000 + round_num * 7919

            vn = run_backward_training(
                games_for_snapshots=games_per_round,
                samples_per_turn=samples_per_turn,
                draws_per_state=draws_per_state,
                sim_time_ms=sim_time_ms,
                bell_time_ms=bell_time_ms,
                threads=resolved_threads,
                priority=resolved_priority,
                output_model=model_path,
                ckpt_dir=ckpt_dir,
                db_path=db_path,
                round_num=round_num,
                seed=seed,
                verbose=True,
                stop_checker=should_stop,
                status_updater=update_status,
                cancel_token=cancel_token,
            )

            if not should_stop() and opening_hands_per_round > 0:
                update_status(phase="opening_book", round_num=round_num)
                populate_opening_book(
                    hands_per_config=opening_hands_per_round,
                    time_limit_ms=opening_time_ms,
                    priority=resolved_priority,
                    db_path=db_path,
                    model_path=model_path,
                    seed=777 + round_num * 313,
                    stop_checker=should_stop,
                    cancel_token=cancel_token,
                )

            if not should_stop():
                update_status(phase="benchmarking", round_num=round_num)
                bench = run_benchmark_snapshot(
                    cache=cache,
                    vn=vn,
                    round_num=round_num,
                    num_games=BENCHMARK_GAMES,
                    threads=resolved_threads,
                    priority=resolved_priority,
                    include_baselines=True,
                    only_missing_baselines=True,
                    seed=BENCHMARK_SEED,
                    cancel_token=cancel_token,
                )
                for b in bench:
                    print(
                        f"[Benchmark R{round_num} | {b['label']}] Mean 6T DMG: {b['mean_6t_dmg']:,.0f} | "
                        f"Hits: {b['mean_hits']:.1f} | 15-Hits/game: {b['forb']:.2f}",
                        flush=True,
                    )

            if should_stop():
                break

            rounds_completed += 1
            if deadline_dt is None:
                break

            elapsed_since_break_min = (time.monotonic() - last_break_m) / 60.0
            if break_every_min > 0 and elapsed_since_break_min >= break_every_min:
                action = cooling_break_loop(
                    break_duration_min * 60.0,
                    deadline_dt=deadline_dt,
                    control_file=control_file,
                    status_updater=update_status,
                )
                last_break_m = time.monotonic()
                if action == "stop":
                    break
    finally:
        watcher_done.set()
        watcher.join(timeout=1.0)
        _read_control_cmd(control_file, clear_stop=True)
        _write_status(status_file, {"state": "idle", "rounds_completed": rounds_completed})
        if is_main and prev_handler is not None:
            try:
                signal.signal(signal.SIGINT, prev_handler)
            except Exception:
                pass

    print(f"[Campaign] Cleanly completed {rounds_completed} round(s). Data saved in {db_path} & {model_path}.", flush=True)
    return rounds_completed


def main() -> None:
    parser = argparse.ArgumentParser(description="GTulu-Stockfish Overnight Offline Mapper")
    parser.add_argument("--until", type=str, default=None, help="Deadline 'dd/mm/yyyy hh:mm'")
    parser.add_argument("--games", type=int, default=80)
    parser.add_argument("--samples-per-turn", type=int, default=240)
    parser.add_argument("--draws", type=int, default=6)
    parser.add_argument("--opening-hands", type=int, default=15)
    parser.add_argument("--sim-ms", type=int, default=80)
    parser.add_argument("--bell-ms", type=int, default=200)
    parser.add_argument("--threads", type=int, default=None)
    parser.add_argument("--priority", default=None, choices=["idle", "below_normal", "normal"])
    parser.add_argument("--break-every-min", type=float, default=60.0)
    parser.add_argument("--break-mins", type=float, default=5.0)
    parser.add_argument("--control-file", type=str, default=None)
    parser.add_argument("--status-file", type=str, default=None)
    args = parser.parse_args()

    run_overnight_campaign(
        until=args.until,
        games_per_round=args.games,
        samples_per_turn=args.samples_per_turn,
        draws_per_state=args.draws,
        opening_hands_per_round=args.opening_hands,
        sim_time_ms=args.sim_ms,
        bell_time_ms=args.bell_ms,
        threads=args.threads,
        priority=args.priority,
        break_every_min=args.break_every_min,
        break_duration_min=args.break_mins,
        control_file=Path(args.control_file) if args.control_file else None,
        status_file=Path(args.status_file) if args.status_file else None,
    )


if __name__ == "__main__":
    main()