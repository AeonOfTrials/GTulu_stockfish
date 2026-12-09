from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import gtulu as g
from gtulu.fsutil import atomic_write_text

ENGINE_VERSION = 2

ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"
ASSETS_BG_DIR = ROOT_DIR / "assets" / "backgrounds"
ASSETS_ICONS_DIR = ROOT_DIR / "assets" / "icons"
VALUE_MODEL_PATH = DATA_DIR / "value_model.bin"
KNOWLEDGE_DB_PATH = DATA_DIR / "knowledge_cache.db"
PRESETS_PATH = DATA_DIR / "presets.json"


# One place for the "fresh combat" defaults: CombatSession(), /api/new and the web form all start from these
# (they match the 'Default Lv60 (E2, 25 EM)' loadout).
DEFAULT_COMBAT: dict = {
    "initial_em": 25,
    "has_e2": True,
    "base_tentacle_dmg": 0.0,
    "tentacle_dmg_bonus_pct": 0.0,
    "atk": 194.0,
    "def_stat": 108.0,
    "mode": "dmg",
    "horizon_turns": 6,
    "time_limit_ms": 2500,
}


@dataclass
class PresetWeights:
    w_dmg: float = 1.0
    w_hits: float = 1e-3
    w_shield: float = 0.0
    w_atk_red: float = 0.0
    single_turn_only: bool = False
    single_turn_em_bonus: float = 0.0


OBJECTIVE_PRESETS: dict[str, PresetWeights] = {
    "dmg": PresetWeights(w_dmg=1.0, w_hits=1e-3),
    "hits": PresetWeights(w_dmg=1e-6, w_hits=1.0),
    "balanced": PresetWeights(w_dmg=1.0, w_hits=250.0, w_shield=15.0, w_atk_red=10.0),
    "turn_burst": PresetWeights(w_dmg=1.0, w_hits=1e-3, single_turn_only=True, single_turn_em_bonus=2500.0),
}


def make_objective(mode: str = "dmg", custom_weights: dict | None = None, horizon_turns: int = 6) -> g.ObjectiveSpec:
    p = OBJECTIVE_PRESETS.get(mode, OBJECTIVE_PRESETS["dmg"])
    obj = g.ObjectiveSpec()
    obj.w_dmg = p.w_dmg
    obj.w_hits = p.w_hits
    obj.w_shield = p.w_shield
    obj.w_atk_red = p.w_atk_red
    obj.horizon_turns = max(1, min(6, int(horizon_turns)))
    obj.single_turn_only = p.single_turn_only
    obj.single_turn_em_bonus = p.single_turn_em_bonus
    if custom_weights:
        for k, v in custom_weights.items():
            if hasattr(obj, k):
                setattr(obj, k, v)
    return obj


def config_signature(cfg: g.Config, obj: g.ObjectiveSpec) -> str:
    payload = (
        f"{cfg.atk:.4f}|{cfg.def_stat:.4f}|{cfg.init_base_tentacle_dmg:.4f}|"
        f"{cfg.tentacle_dmg_bonus_pct:.6f}|{int(cfg.has_e2)}|{cfg.resolved_max_em()}|"
        f"{obj.w_dmg:.6g}|{obj.w_hits:.6g}|{obj.w_shield:.6g}|{obj.w_atk_red:.6g}|"
        f"{int(obj.horizon_turns)}|{int(obj.single_turn_only)}|{obj.single_turn_em_bonus:.6g}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class PresetStore:
    """Manages saved GTulu character stat loadouts in data/presets.json."""

    def __init__(self, path: Path = PRESETS_PATH):
        self.path = Path(path)
        self._lock = threading.RLock()      # the HTTP server is threaded: serialize read-modify-write cycles
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            defaults = [
                {
                    "name": "Default Lv60 (E2, 25 EM)",
                    "atk": 194.0, "def_stat": 108.0, "initial_em": 25,
                    "has_mirror": False, "has_e2": True,
                    "base_tentacle_dmg": 0.0, "tentacle_dmg_bonus_pct": 0.0,
                    "mode": "dmg", "horizon_turns": 6,
                },
                {
                    "name": "Mirror 65 + Tentacle Team (E2)",
                    "atk": 194.0, "def_stat": 108.0, "initial_em": 60,
                    "has_mirror": True, "has_e2": True,
                    "base_tentacle_dmg": 100.0, "tentacle_dmg_bonus_pct": 0.5,
                    "mode": "dmg", "horizon_turns": 6,
                },
            ]
            atomic_write_text(self.path, json.dumps(defaults, indent=2))

    def list_presets(self) -> list[dict]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def save_preset(self, preset: dict) -> list[dict]:
        name = str(preset.get("name", "")).strip()
        if not name:
            raise ValueError("Preset name is required")
        with self._lock:
            items = [x for x in self.list_presets() if x.get("name") != name]
            items.append(preset)
            atomic_write_text(self.path, json.dumps(items, indent=2))
            return items

    def delete_preset(self, name: str) -> list[dict]:
        with self._lock:
            items = [x for x in self.list_presets() if x.get("name") != name]
            atomic_write_text(self.path, json.dumps(items, indent=2))
            return items


class KnowledgeCache:
    """SQLite offline Opening Book, Deep-Search Cache & Training/Benchmark Analytics Store."""

    def __init__(self, db_path: Path = KNOWLEDGE_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=15.0)
        con.execute("PRAGMA journal_mode=WAL;")
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS cache (
                    zobrist_hex TEXT NOT NULL,
                    cfg_sig TEXT NOT NULL,
                    turn INTEGER NOT NULL,
                    completed_pass INTEGER NOT NULL,
                    nodes_visited INTEGER NOT NULL,
                    ranked_json TEXT NOT NULL,
                    engine_version INTEGER NOT NULL DEFAULT 2,
                    PRIMARY KEY (zobrist_hex, cfg_sig)
                )
                """
            )
            # Safe migration for existing DBs created before engine_version column existed
            cols = {r[1] for r in con.execute("PRAGMA table_info(cache)").fetchall()}
            if "engine_version" not in cols:
                con.execute("ALTER TABLE cache ADD COLUMN engine_version INTEGER NOT NULL DEFAULT 1")

            con.execute(
                """
                CREATE TABLE IF NOT EXISTS configs_meta (
                    cfg_sig TEXT PRIMARY KEY,
                    initial_em INTEGER NOT NULL,
                    has_e2 INTEGER NOT NULL,
                    has_mirror INTEGER NOT NULL,
                    base_tent REAL NOT NULL,
                    tent_bonus REAL NOT NULL,
                    horizon_turns INTEGER NOT NULL,
                    w_dmg REAL NOT NULL,
                    w_hits REAL NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS state_meta (
                    zobrist_hex TEXT NOT NULL,
                    cfg_sig TEXT NOT NULL,
                    turn INTEGER NOT NULL,
                    etched_memory INTEGER NOT NULL,
                    PRIMARY KEY (zobrist_hex, cfg_sig)
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS training_rounds (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    round_num INTEGER NOT NULL,
                    turn INTEGER NOT NULL,
                    samples_count INTEGER NOT NULL,
                    draws_per_state INTEGER NOT NULL,
                    mean_log_res REAL NOT NULL,
                    rmse_log REAL NOT NULL,
                    mean_true_dmg REAL NOT NULL,
                    mean_true_hits REAL NOT NULL,
                    elapsed_sec REAL NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS benchmark_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    round_num INTEGER NOT NULL,
                    label TEXT NOT NULL,
                    num_games INTEGER NOT NULL,
                    initial_em INTEGER NOT NULL,
                    has_e2 INTEGER NOT NULL,
                    base_tent REAL NOT NULL,
                    mean_6t_dmg REAL NOT NULL,
                    median_6t_dmg REAL NOT NULL,
                    p90_6t_dmg REAL NOT NULL,
                    mean_hits REAL NOT NULL,
                    forbidden_per_game REAL NOT NULL,
                    mean_pleiades_turns REAL NOT NULL,
                    mean_antares_turns REAL NOT NULL,
                    mean_scutum_turns REAL NOT NULL,
                    mean_mixed_turns
                    REAL
                    NOT
                    NULL,
                    eval_seed
                    INTEGER
                    NOT
                    NULL
                    DEFAULT
                    0
                )
                """
            )
            b_cols = {r[1] for r in con.execute("PRAGMA table_info(benchmark_runs)").fetchall()}
            if "eval_seed" not in b_cols:
                con.execute("ALTER TABLE benchmark_runs ADD COLUMN eval_seed INTEGER NOT NULL DEFAULT 0")

    def lookup(self, state: g.GameState, cfg: g.Config, obj: g.ObjectiveSpec) -> dict | None:
        zhex = f"{state.zobrist_hash():016x}"
        sig = config_signature(cfg, obj)
        with self._connect() as con:
            row = con.execute(
                "SELECT completed_pass, nodes_visited, ranked_json, engine_version FROM cache WHERE zobrist_hex=? AND cfg_sig=?",
                (zhex, sig),
            ).fetchone()
        if row is None:
            return None
        return {
            "source": "offline_cache",
            "completed_pass": row[0],
            "nodes_visited": row[1],
            "ranked": json.loads(row[2]),
            "stale": int(row[3]) < ENGINE_VERSION,
        }

    def store(self, state: g.GameState, cfg: g.Config, obj: g.ObjectiveSpec, res: g.SearchResult) -> None:
        if not res.ranked_actions:
            return
        zhex = f"{state.zobrist_hash():016x}"
        sig = config_signature(cfg, obj)
        ranked = [
            {
                "action": ae.action.to_string(),
                "score": ae.eval.score,
                "total_dmg": ae.eval.total_dmg,
                "turn_dmg": ae.eval.turn_dmg,
                "turn_hits": ae.eval.turn_hits,
                "total_hits": ae.eval.total_hits,
                "prob_15_hits": ae.eval.prob_15_hits,
                "prob_12plus_hits": ae.eval.prob_12plus_hits,
                "end_em": ae.eval.end_em,
                "shield": ae.eval.shield,
                "atk_red": ae.eval.atk_red,
            }
            for ae in res.ranked_actions
        ]
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO cache (zobrist_hex, cfg_sig, turn, completed_pass, nodes_visited, ranked_json, engine_version)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(zobrist_hex, cfg_sig) DO UPDATE SET
                    completed_pass=MAX(completed_pass, excluded.completed_pass),
                    nodes_visited=CASE WHEN cache.engine_version < excluded.engine_version OR excluded.nodes_visited >= cache.nodes_visited
                                       THEN excluded.nodes_visited ELSE cache.nodes_visited END,
                    ranked_json=CASE WHEN cache.engine_version < excluded.engine_version OR excluded.nodes_visited >= cache.nodes_visited
                                     THEN excluded.ranked_json ELSE cache.ranked_json END,
                    engine_version=MAX(cache.engine_version, excluded.engine_version)
                """,
                (zhex, sig, int(state.turn), int(res.completed_pass), int(res.nodes_visited), json.dumps(ranked), ENGINE_VERSION),
            )
            con.execute(
                """
                INSERT OR IGNORE INTO configs_meta (
                    cfg_sig, initial_em, has_e2, has_mirror, base_tent, tent_bonus, horizon_turns, w_dmg, w_hits
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sig,
                    int(cfg.initial_etched_memory),
                    int(cfg.has_e2),
                    int(cfg.resolved_max_em() == 65),
                    float(cfg.init_base_tentacle_dmg),
                    float(cfg.tentacle_dmg_bonus_pct),
                    int(obj.horizon_turns),
                    float(obj.w_dmg),
                    float(obj.w_hits),
                ),
            )
            con.execute(
                """
                INSERT OR REPLACE INTO state_meta (zobrist_hex, cfg_sig, turn, etched_memory)
                VALUES (?, ?, ?, ?)
                """,
                (zhex, sig, int(state.turn), int(state.etched_memory)),
            )

    def log_training_round(
        self,
        round_num: int,
        turn: int,
        samples_count: int,
        draws_per_state: int,
        mean_log_res: float,
        rmse_log: float,
        mean_true_dmg: float,
        mean_true_hits: float,
        elapsed_sec: float,
    ) -> None:
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO training_rounds (
                    ts, round_num, turn, samples_count, draws_per_state,
                    mean_log_res, rmse_log, mean_true_dmg, mean_true_hits, elapsed_sec
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now().isoformat(timespec="seconds"),
                    int(round_num),
                    int(turn),
                    int(samples_count),
                    int(draws_per_state),
                    float(mean_log_res),
                    float(rmse_log),
                    float(mean_true_dmg),
                    float(mean_true_hits),
                    float(elapsed_sec),
                ),
            )

    def log_benchmark_run(
        self,
        round_num: int,
        label: str,
        num_games: int,
        cfg: g.Config,
        mean_6t_dmg: float,
        median_6t_dmg: float,
        p90_6t_dmg: float,
        mean_hits: float,
        forbidden_per_game: float,
        mean_pleiades: float,
        mean_antares: float,
        mean_scutum: float,
        mean_mixed: float,
            eval_seed: int = 0,
    ) -> None:
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO benchmark_runs (
                    ts, round_num, label, num_games, initial_em, has_e2, base_tent,
                    mean_6t_dmg, median_6t_dmg, p90_6t_dmg, mean_hits, forbidden_per_game,
                    mean_pleiades_turns, mean_antares_turns, mean_scutum_turns, mean_mixed_turns,
                    eval_seed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    datetime.now().isoformat(timespec="seconds"),
                    int(round_num),
                    label,
                    int(num_games),
                    int(cfg.initial_etched_memory),
                    int(cfg.has_e2),
                    float(cfg.init_base_tentacle_dmg),
                    float(mean_6t_dmg),
                    float(median_6t_dmg),
                    float(p90_6t_dmg),
                    float(mean_hits),
                    float(forbidden_per_game),
                    float(mean_pleiades),
                    float(mean_antares),
                    float(mean_scutum),
                    float(mean_mixed),
                    int(eval_seed),
                ),
            )

    def has_benchmark_baseline(self, label: str, num_games: int, eval_seed: int) -> bool:
        with self._connect() as con:
            row = con.execute(
                "SELECT 1 FROM benchmark_runs WHERE label=? AND num_games=? AND eval_seed=? LIMIT 1",
                (label, int(num_games), int(eval_seed)),
            ).fetchone()
        return row is not None

    # ==================== DATABASE MANAGEMENT ====================

    def get_db_inventory(self, model_path: Path = VALUE_MODEL_PATH) -> dict:
        with self._connect() as con:
            cache_cnt = con.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
            stale_cnt = con.execute("SELECT COUNT(*) FROM cache WHERE engine_version < ?", (ENGINE_VERSION,)).fetchone()[0]
            cfg_cnt = con.execute("SELECT COUNT(*) FROM configs_meta").fetchone()[0]
            state_cnt = con.execute("SELECT COUNT(*) FROM state_meta").fetchone()[0]
            train_cnt = con.execute("SELECT COUNT(*) FROM training_rounds").fetchone()[0]
            bench_cnt = con.execute("SELECT COUNT(*) FROM benchmark_runs").fetchone()[0]

        ckpts = []
        ckpt_total_kb = 0.0
        for t in range(1, 7):
            p = self.db_path.parent / f"ckpt_turn{t}.npz"
            if p.exists():
                n = 0
                try:
                    import numpy as np
                    with np.load(p) as d:
                        n = int(d["X"].shape[0])
                except Exception:
                    pass
                sz = round(p.stat().st_size / 1024.0, 1)
                ckpt_total_kb += sz
                ckpts.append({"turn": t, "samples": n, "cap": 8000, "size_kb": sz})
            else:
                ckpts.append({"turn": t, "samples": 0, "cap": 8000, "size_kb": 0.0})

        wal_path = Path(str(self.db_path) + "-wal")
        db_kb = round((self.db_path.stat().st_size if self.db_path.exists() else 0) / 1024.0, 1)
        wal_kb = round((wal_path.stat().st_size if wal_path.exists() else 0) / 1024.0, 1)
        model_kb = round((model_path.stat().st_size if model_path.exists() else 0) / 1024.0, 1)

        return {
            "db_path": str(self.db_path),
            "db_size_kb": db_kb,
            "wal_size_kb": wal_kb,
            "ckpt_total_kb": round(ckpt_total_kb, 1),
            "total_footprint_kb": round(db_kb + wal_kb + model_kb + ckpt_total_kb, 1),
            "engine_version": ENGINE_VERSION,
            "cache_rows": int(cache_cnt),
            "stale_cache_rows": int(stale_cnt),
            "configs_rows": int(cfg_cnt),
            "state_meta_rows": int(state_cnt),
            "training_rows": int(train_cnt),
            "benchmark_rows": int(bench_cnt),
            "model_exists": model_path.exists(),
            "model_size_kb": model_kb,
            "model_mtime": datetime.fromtimestamp(model_path.stat().st_mtime).isoformat(
                timespec="seconds") if model_path.exists() else None,
            "checkpoints": ckpts,
        }

    def browse_table(
            self,
            table: str,
            limit: int = 30,
            offset: int = 0,
            turn_filter: str = "all",
            stale_only: bool = False,
            search: str = "",
    ) -> dict:
        lim = max(1, min(100, int(limit)))
        off = max(0, int(offset))
        q = search.strip()

        with self._connect() as con:
            if table == "cache":
                clauses = []
                params: list = []
                if turn_filter in ("1", "2", "3", "4", "5", "6"):
                    clauses.append("c.turn = ?")
                    params.append(int(turn_filter))
                if stale_only:
                    clauses.append("c.engine_version < ?")
                    params.append(ENGINE_VERSION)
                if q:
                    clauses.append("(c.zobrist_hex LIKE ? OR c.ranked_json LIKE ?)")
                    params.extend([f"%{q}%", f"%{q}%"])
                w = ("WHERE " + " AND ".join(clauses)) if clauses else ""
                total = con.execute(f"SELECT COUNT(*) FROM cache c {w}", params).fetchone()[0]
                raw_rows = con.execute(
                    f"""
                    SELECT c.zobrist_hex, c.cfg_sig, c.turn, c.completed_pass, c.nodes_visited,
                           c.engine_version, COALESCE(sm.etched_memory, cm.initial_em, -1) AS em,
                           COALESCE(cm.has_e2, 0) AS has_e2, c.ranked_json
                    FROM cache c
                    LEFT JOIN state_meta sm ON c.zobrist_hex = sm.zobrist_hex AND c.cfg_sig = sm.cfg_sig
                    LEFT JOIN configs_meta cm ON c.cfg_sig = cm.cfg_sig
                    {w}
                    ORDER BY c.turn ASC, c.nodes_visited DESC
                    LIMIT ? OFFSET ?
                    """,
                    [*params, lim, off],
                ).fetchall()
                rows = []
                for r in raw_rows:
                    ranked = json.loads(r[8]) if r[8] else []
                    top = ranked[0] if ranked else {}
                    rows.append({
                        "zobrist_hex": r[0], "cfg_sig": r[1], "turn": r[2],
                        "completed_pass": r[3], "nodes_visited": r[4],
                        "engine_version": r[5], "stale": int(r[5]) < ENGINE_VERSION,
                        "em": r[6], "has_e2": bool(r[7]),
                        "top_action": top.get("action", "-"),
                        "top_dmg": round(float(top.get("total_dmg", 0.0)), 1),
                        "top_hits": round(float(top.get("turn_hits", 0.0)), 2),
                        "ranked": ranked[:6],
                    })
                return {"table": table, "total": int(total), "rows": rows}

            if table == "training_rounds":
                clauses = []
                params = []
                if turn_filter in ("1", "2", "3", "4", "5", "6"):
                    clauses.append("turn = ?")
                    params.append(int(turn_filter))
                w = ("WHERE " + " AND ".join(clauses)) if clauses else ""
                total = con.execute(f"SELECT COUNT(*) FROM training_rounds {w}", params).fetchone()[0]
                raw_rows = con.execute(
                    f"""
                    SELECT id, ts, round_num, turn, samples_count, draws_per_state,
                           mean_log_res, rmse_log, mean_true_dmg, mean_true_hits, elapsed_sec
                    FROM training_rounds {w}
                    ORDER BY id DESC LIMIT ? OFFSET ?
                    """,
                    [*params, lim, off],
                ).fetchall()
                rows = [
                    {
                        "id": r[0], "ts": r[1], "round_num": r[2], "turn": r[3],
                        "samples": r[4], "draws": r[5], "mean_log_res": round(r[6], 4),
                        "rmse_log": round(r[7], 4), "mean_true_dmg": round(r[8], 1),
                        "mean_true_hits": round(r[9], 2), "elapsed_sec": round(r[10], 2),
                    }
                    for r in raw_rows
                ]
                return {"table": table, "total": int(total), "rows": rows}

            if table == "benchmark_runs":
                clauses = []
                params = []
                if q:
                    clauses.append("label LIKE ?")
                    params.append(f"%{q}%")
                w = ("WHERE " + " AND ".join(clauses)) if clauses else ""
                total = con.execute(f"SELECT COUNT(*) FROM benchmark_runs {w}", params).fetchone()[0]
                raw_rows = con.execute(
                    f"""
                    SELECT id, ts, round_num, label, num_games, initial_em, has_e2, eval_seed,
                           mean_6t_dmg, median_6t_dmg, p90_6t_dmg, mean_hits, forbidden_per_game
                    FROM benchmark_runs {w}
                    ORDER BY id DESC LIMIT ? OFFSET ?
                    """,
                    [*params, lim, off],
                ).fetchall()
                rows = [
                    {
                        "id": r[0], "ts": r[1], "round_num": r[2], "label": r[3],
                        "num_games": r[4], "initial_em": r[5], "has_e2": bool(r[6]),
                        "eval_seed": int(r[7]),
                        "mean_6t_dmg": round(r[8], 1), "median_6t_dmg": round(r[9], 1),
                        "p90_6t_dmg": round(r[10], 1), "mean_hits": round(r[11], 2),
                        "forbidden_per_game": round(r[12], 2),
                    }
                    for r in raw_rows
                ]
                return {"table": table, "total": int(total), "rows": rows}

            if table == "configs_meta":
                total = con.execute("SELECT COUNT(*) FROM configs_meta").fetchone()[0]
                raw_rows = con.execute(
                    """
                    SELECT cfg_sig,
                           initial_em,
                           has_e2,
                           has_mirror,
                           base_tent,
                           tent_bonus,
                           horizon_turns,
                           w_dmg,
                           w_hits
                    FROM configs_meta LIMIT ?
                    OFFSET ?
                    """,
                    (lim, off),
                ).fetchall()
                rows = [
                    {
                        "cfg_sig": r[0], "initial_em": r[1], "has_e2": bool(r[2]),
                        "has_mirror": bool(r[3]), "base_tent": r[4],
                        "tent_bonus_pct": round(r[5] * 100, 1), "horizon_turns": r[6],
                        "w_dmg": r[7], "w_hits": r[8],
                    }
                    for r in raw_rows
                ]
                return {"table": table, "total": int(total), "rows": rows}

        raise ValueError(f"Unsupported table '{table}'")

    def delete_cache_row(self, zobrist_hex: str, cfg_sig: str) -> bool:
        with self._connect() as con:
            cur = con.execute(
                "DELETE FROM cache WHERE zobrist_hex = ? AND cfg_sig = ?",
                (zobrist_hex, cfg_sig),
            )
            con.execute(
                "DELETE FROM state_meta WHERE zobrist_hex = ? AND cfg_sig = ?",
                (zobrist_hex, cfg_sig),
            )
            return cur.rowcount > 0

    def clear_replay_checkpoints(self) -> int:
        deleted = 0
        for t in range(1, 7):
            p = self.db_path.parent / f"ckpt_turn{t}.npz"
            if p.exists():
                p.unlink()
                deleted += 1
        return deleted

    def purge_stale_cache(self) -> int:
        with self._connect() as con:
            cur = con.execute("DELETE FROM cache WHERE engine_version < ?", (ENGINE_VERSION,))
            deleted = cur.rowcount
            con.execute(
                "DELETE FROM state_meta WHERE NOT EXISTS (SELECT 1 FROM cache c WHERE c.zobrist_hex = state_meta.zobrist_hex AND c.cfg_sig = state_meta.cfg_sig)"
            )
            return int(deleted)

    def clear_opening_cache(self) -> int:
        with self._connect() as con:
            cur = con.execute("DELETE FROM cache")
            con.execute("DELETE FROM state_meta")
            con.execute("DELETE FROM configs_meta")
            return int(cur.rowcount)

    def clear_history(self) -> dict:
        with self._connect() as con:
            t_del = con.execute("DELETE FROM training_rounds").rowcount
            b_del = con.execute("DELETE FROM benchmark_runs").rowcount
            return {"training_deleted": int(t_del), "benchmark_deleted": int(b_del)}

    def vacuum(self) -> None:
        con = sqlite3.connect(self.db_path, timeout=15.0, isolation_level=None)
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            con.execute("VACUUM;")
        finally:
            con.close()

    def get_analytics_summary(
            self,
            model_path: Path = VALUE_MODEL_PATH,
            e2_filter: str = "all",
            turn_filter: str = "all",
    ) -> dict:
        with self._connect() as con:
            total_cached = con.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
            stale_cached = con.execute("SELECT COUNT(*) FROM cache WHERE engine_version < ?", (ENGINE_VERSION,)).fetchone()[0]
            by_turn_rows = con.execute("SELECT turn, COUNT(*) FROM cache GROUP BY turn ORDER BY turn").fetchall()
            cached_by_turn = {str(t): cnt for t, cnt in by_turn_rows}

            train_rows = con.execute(
                """
                SELECT round_num, turn, samples_count, draws_per_state, mean_log_res, rmse_log,
                       mean_true_dmg, mean_true_hits, elapsed_sec, ts
                FROM training_rounds ORDER BY id ASC
                """
            ).fetchall()

            bench_rows = con.execute(
                """
                SELECT round_num, label, num_games, initial_em, has_e2, base_tent,
                       mean_6t_dmg, median_6t_dmg, p90_6t_dmg, mean_hits, forbidden_per_game,
                       mean_pleiades_turns,
                       mean_antares_turns,
                       mean_scutum_turns,
                       mean_mixed_turns,
                       ts,
                       eval_seed
                FROM benchmark_runs ORDER BY id ASC
                """
            ).fetchall()

            clauses = []
            params: list = []
            if e2_filter == "e2":
                clauses.append("cm.has_e2 = 1")
            elif e2_filter == "no_e2":
                clauses.append("cm.has_e2 = 0")
            if turn_filter in ("1", "2", "3", "4", "5", "6"):
                clauses.append("c.turn = ?")
                params.append(int(turn_filter))
            where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""

            cache_rows = con.execute(
                f"""
                            SELECT c.turn, c.ranked_json, COALESCE(sm.etched_memory, cm.initial_em, -1) AS em
                            FROM cache c
                            LEFT JOIN state_meta sm ON c.zobrist_hex = sm.zobrist_hex AND c.cfg_sig = sm.cfg_sig
                            LEFT JOIN configs_meta cm ON c.cfg_sig = cm.cfg_sig
                            {where_sql}
                            """,
                params,
            ).fetchall()

        bellman_by_turn: dict[str, int] = {}
        bellman_total = 0
        for t in range(1, 7):
            ckpt = self.db_path.parent / f"ckpt_turn{t}.npz"
            if ckpt.exists():
                try:
                    import numpy as np
                    with np.load(ckpt) as d:
                        n = int(d["X"].shape[0])
                        bellman_by_turn[str(t)] = n
                        bellman_total += n
                except Exception:
                    pass

        em_buckets = [
            ("0-10", 0, 10),
            ("11-20", 11, 20),
            ("21-30", 21, 30),
            ("31-40", 31, 40),
            ("41-50", 41, 50),
            ("51-65", 51, 65),
        ]
        bucket_acc = {lbl: {"hits": [], "p15": [], "p12": []} for lbl, _, _ in em_buckets}
        action_mix: dict[str, dict[str, int]] = {str(t): {} for t in range(1, 7)}

        for t, r_json, em in cache_rows:
            try:
                ranked = json.loads(r_json)
            except Exception:
                continue
            if not ranked:
                continue
            top = ranked[0]
            act = str(top.get("action", ""))
            if act.startswith("PLAY A"):
                cat = "Antares"
            elif act.startswith("PLAY S"):
                cat = "Scutum"
            elif act.startswith("PLAY P"):
                cat = "Pleiades"
            elif act.startswith("RUNE "):
                cat = act.replace("RUNE ", "").replace("(0)", "")
            else:
                cat = "Other"
            t_key = str(t)
            if t_key in action_mix:
                action_mix[t_key][cat] = action_mix[t_key].get(cat, 0) + 1

            if em >= 0:
                for lbl, lo, hi in em_buckets:
                    if lo <= em <= hi:
                        bucket_acc[lbl]["hits"].append(float(top.get("turn_hits", 0.0)))
                        bucket_acc[lbl]["p15"].append(float(top.get("prob_15_hits", 0.0)))
                        bucket_acc[lbl]["p12"].append(float(top.get("prob_12plus_hits", 0.0)))
                        break

        hits_vs_em = []
        for lbl, _, _ in em_buckets:
            d = bucket_acc[lbl]
            cnt = len(d["hits"])
            hits_vs_em.append({
                "bucket": lbl,
                "count": cnt,
                "avg_hits": round(sum(d["hits"]) / cnt, 2) if cnt else 0.0,
                "avg_p15_pct": round(100.0 * sum(d["p15"]) / cnt, 1) if cnt else 0.0,
                "avg_p12_pct": round(100.0 * sum(d["p12"]) / cnt, 1) if cnt else 0.0,
            })

        vn = g.ValueNetEvaluator()
        model_exists = model_path.exists()
        trained_turns = [False] * 6
        if model_exists and vn.load_binary(str(model_path)):
            trained_turns = [bool(vn.has_turn_net(t)) for t in range(1, 7)]

        db_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0
        model_bytes = model_path.stat().st_size if model_exists else 0
        model_mtime = datetime.fromtimestamp(model_path.stat().st_mtime).isoformat(timespec="seconds") if model_exists else None

        bench_games_total = sum(int(r[2]) for r in bench_rows)
        training_history = [
            {
                "round": r[0], "turn": r[1], "samples": r[2], "draws": r[3],
                "mean_log_res": round(r[4], 4), "rmse_log": round(r[5], 4),
                "mean_true_dmg": round(r[6], 1), "mean_true_hits": round(r[7], 2),
                "elapsed_sec": round(r[8], 2), "ts": r[9],
            }
            for r in train_rows
        ]
        benchmarks = [
            {
                "round": r[0], "label": r[1], "num_games": r[2], "initial_em": r[3],
                "has_e2": bool(r[4]), "base_tent": r[5],
                "mean_6t_dmg": round(r[6], 1), "median_6t_dmg": round(r[7], 1), "p90_6t_dmg": round(r[8], 1),
                "mean_hits": round(r[9], 2), "forbidden_per_game": round(r[10], 3),
                "mean_pleiades": round(r[11], 2), "mean_antares": round(r[12], 2),
                "mean_scutum": round(r[13], 2), "mean_mixed": round(r[14], 2), "ts": r[15],
                "eval_seed": int(r[16]),
            }
            for r in bench_rows
        ]

        return {
            "counts": {
                "cached_states": int(total_cached),
                "stale_cached_states": int(stale_cached),
                "cached_by_turn": cached_by_turn,
                "bellman_samples_total": int(bellman_total),
                "bellman_by_turn": bellman_by_turn,
                "training_round_entries": len(training_history),
                "max_round": max((x["round"] for x in training_history), default=0),
                "benchmark_games_total": int(bench_games_total),
                "db_size_kb": round(db_bytes / 1024.0, 1),
                "model_exists": model_exists,
                "model_size_kb": round(model_bytes / 1024.0, 1),
                "model_mtime": model_mtime,
                "trained_turns": trained_turns,
            },
            "training_history": training_history,
            "benchmarks": benchmarks,
            "hits_vs_em": hits_vs_em,
            "action_mix": action_mix,
        }