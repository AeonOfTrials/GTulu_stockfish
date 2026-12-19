from __future__ import annotations

import contextlib
import copy
import json
import os
import threading
import traceback
from pathlib import Path

import gtulu as g
from gtulu.lines import ranked_to_dicts
from gtulu.config import DEFAULT_COMBAT, KNOWLEDGE_DB_PATH, VALUE_MODEL_PATH, KnowledgeCache, make_objective
from gtulu.parser import parse_action_code, state_to_dict


def _res_to_ranked(res: g.SearchResult) -> list[dict]:
    return ranked_to_dicts(res)


def _parse_rune_grant(code: str) -> tuple[g.Rune, int]:
    """Parse 'AL' -> (Rune.Alter, 5) or 'AL(0)' / 'AL0' -> (Rune.Alter, 0)."""
    s = str(code).strip().upper()
    is_zero = s.endswith("(0)") or s.endswith("0")
    r_str = s[:-3] if s.endswith("(0)") else (s[:-1] if s.endswith("0") else s)
    return g.str_to_rune(r_str), (0 if is_zero else 5)


def _split_draw_and_conjured(card_codes: list[str]) -> tuple[list[int], list[int]]:
    """Standard codes draw from draw/discard; '+CODE' conjures an extra copy straight into hand."""
    deck_cards: list[int] = []
    conjured: list[int] = []
    for raw in card_codes:
        tok = str(raw).strip()
        if tok.startswith("+"):
            conjured.append(g.str_to_card(tok[1:]))
        else:
            deck_cards.append(g.str_to_card(tok))
    return deck_cards, conjured


VALID_PHASES = frozenset({
    "awaiting_turn_draw", "ready", "awaiting_herald", "awaiting_beckon",
    "awaiting_expand", "awaiting_alter", "awaiting_recast", "finished",
})


def check_state_invariants(s: g.GameState, cfg: g.Config, phase: str) -> None:
    """Reject impossible states (hand-edited / corrupted save files) before they reach the engine."""
    if phase not in VALID_PHASES:
        raise ValueError(f"Unknown phase '{phase}'")
    if not 1 <= int(s.turn) <= 7:
        raise ValueError(f"Turn must be 1..7 (got {int(s.turn)})")
    if int(s.max_etched_memory) != int(cfg.resolved_max_em()):
        raise ValueError("Etched Memory cap does not match the configuration (Mirror / initial EM)")
    if int(s.etched_memory) > int(s.max_etched_memory):
        raise ValueError(f"Etched Memory {int(s.etched_memory)} exceeds the cap {int(s.max_etched_memory)}")
    if int(s.orbit_len) > 3:
        raise ValueError("Orbit cannot hold more than 3 Asterisms")
    total = int(s.total_asterisms_conserved())
    if total < 45 or total > 90:
        raise ValueError(f"The Asterism deck must hold 45..90 cards (found {total})")


class CombatSession:
    def __init__(self, db_path: Path = KNOWLEDGE_DB_PATH, model_path: Path = VALUE_MODEL_PATH):
        self.lock = threading.Lock()
        self._solver_lock = threading.Lock()   # ExpectimaxSolver is not thread-safe: one search at a time
        self.model_path = Path(model_path)
        self.cache = KnowledgeCache(db_path)
        self.vn = g.ValueNetEvaluator()
        self.model_loaded = self.model_path.exists() and self.vn.load_binary(str(self.model_path))
        self.solver = g.ExpectimaxSolver()
        if self.model_loaded:
            self.solver.set_value_net(self.vn)

        self.cancel_token = g.CancelToken()
        self.searching = False
        self._search_gen = 0
        self._search_thread: threading.Thread | None = None
        self._last_analysis: dict | None = None
        self.analysis_version = 0       # bumps whenever the ranking shown in the UI changes
        self.state_version = 0          # bumps whenever the board (hand, orbit, log, config) changes
        self.last_error: str | None = None      # last background-search failure, shown by the UI

        self.cfg = g.Config()
        self.mode = "dmg"
        self.horizon_turns = 6
        self.custom_weights: dict = {}
        self.time_limit_ms = 2500
        self.process_priority = "below_normal"

        self.state = g.create_initial_state(self.cfg)
        self.phase = "awaiting_turn_draw"
        self.pending_meta: dict = {}

        self.total_dmg = 0.0
        self.total_hits = 0
        self.total_shield = 0.0
        self.total_atk_red = 0.0
        self.forbidden_count = 0
        self.turn_dmg = 0.0
        self.turn_log: list[dict] = []
        self._undo_stack: list[dict] = []
        self.new_combat()      # a fresh session runs the shared defaults, i.e. what the web form shows

    @property
    def last_analysis(self) -> dict | None:
        return self._last_analysis

    @last_analysis.setter
    def last_analysis(self, value: dict | None) -> None:
        self._last_analysis = value
        self.analysis_version += 1

    def _solve(self, method: str, *args):
        """Call a solver method with exclusive use of the solver and its transposition table."""
        with self._solver_lock:
            return getattr(self.solver, method)(*args)

    def stop_background_search(self) -> None:
        with self.lock:
            self._search_gen += 1
            self.cancel_token.cancel()
            th = self._search_thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=1.0)
        with self.lock:
            self.searching = False

    def reload_model(self) -> bool:
        self.stop_background_search()
        with self.lock:
            fresh = g.ValueNetEvaluator()
            ok = self.model_path.exists() and fresh.load_binary(str(self.model_path))
            if ok:
                self.vn = fresh
                with self._solver_lock:
                    self.solver.set_value_net(self.vn)
                self.model_loaded = True
            else:
                with self._solver_lock:
                    self.solver.set_value_net(None)
                self.model_loaded = False
            self.last_analysis = None
            return self.model_loaded

    def analytics_summary(self) -> dict:
        return self.cache.get_analytics_summary(self.model_path)

    def run_quick_benchmark(self, num_games: int = 20) -> dict:
        from gtulu.offline_trainer import BENCHMARK_SEED, run_benchmark_snapshot
        with self.lock:
            summary = self.cache.get_analytics_summary(self.model_path)
            cur_r = int(summary["counts"]["max_round"])
            ev = self.vn if self.model_loaded else None
            pri = self.process_priority
        res = run_benchmark_snapshot(
            cache=self.cache,
            vn=ev,
            round_num=cur_r,
            num_games=num_games,
            threads=min(4, os.cpu_count() or 2),
            priority=pri,
            include_baselines=True,
            only_missing_baselines=False,
            seed=BENCHMARK_SEED,
        )
        return {"benchmarks": res}

    def _push_undo(self) -> None:
        self.state_version += 1
        self._undo_stack.append({
            "state": self.state.copy(),
            "phase": self.phase,
            "pending_meta": copy.deepcopy(self.pending_meta),
            "total_dmg": self.total_dmg,
            "total_hits": self.total_hits,
            "total_shield": self.total_shield,
            "total_atk_red": self.total_atk_red,
            "forbidden_count": self.forbidden_count,
            "turn_dmg": self.turn_dmg,
            "turn_log": copy.deepcopy(self.turn_log),
            "last_analysis": copy.deepcopy(self.last_analysis),
        })

    def _restore(self, snap: dict) -> None:
        self.state_version += 1
        self.state = snap["state"]
        self.phase = snap["phase"]
        self.pending_meta = snap["pending_meta"]
        self.total_dmg = snap["total_dmg"]
        self.total_hits = snap["total_hits"]
        self.total_shield = snap["total_shield"]
        self.total_atk_red = snap["total_atk_red"]
        self.forbidden_count = snap["forbidden_count"]
        self.turn_dmg = snap["turn_dmg"]
        self.turn_log = snap["turn_log"]
        self.last_analysis = snap["last_analysis"]

    @contextlib.contextmanager
    def _txn(self):
        """Run one mutation as a transaction (call with self.lock held).

        Pushes an undo snapshot; if the body raises, the session is restored from that snapshot and the
        snapshot is dropped, so a rejected input leaves no trace (state, log and undo stack are unchanged).
        """
        versions = (self.state_version, self.analysis_version)
        self._push_undo()
        try:
            yield
        except BaseException:
            self._restore(self._undo_stack.pop())
            self.state_version, self.analysis_version = versions     # nothing changed, so nothing to redraw
            raise

    def _grant_cards_and_runes(self, deck_cards: list[int], conjured: list[int],
                               parsed_runes: list[tuple[g.Rune, int]]) -> None:
        if deck_cards:
            g.apply_manual_draw(self.state, deck_cards)
        if conjured:
            hand = list(self.state.hand_ast)
            for cid in conjured:
                if hand[cid] + self.state.draw_hist[cid] + self.state.discard_hist[cid] >= 45:
                    raise ValueError(f"Too many copies of {g.card_to_str(cid)}")
                hand[cid] += 1
            self.state.hand_ast = hand
        if parsed_runes:
            r5 = list(self.state.hand_rune_5)
            r0 = list(self.state.hand_rune_0)
            for rune_obj, tier in parsed_runes:
                if tier == 0:
                    r0[int(rune_obj)] += 1
                else:
                    r5[int(rune_obj)] += 1
            self.state.hand_rune_5 = r5
            self.state.hand_rune_0 = r0

    def undo(self) -> bool:
        self.stop_background_search()
        with self.lock:
            if not self._undo_stack:
                return False
            self._restore(self._undo_stack.pop())
            return True

    def new_combat(
        self,
        initial_em: int = DEFAULT_COMBAT["initial_em"],
        has_mirror: bool | None = None,
        has_e2: bool = DEFAULT_COMBAT["has_e2"],
        base_tentacle_dmg: float = DEFAULT_COMBAT["base_tentacle_dmg"],
        tentacle_dmg_bonus_pct: float = DEFAULT_COMBAT["tentacle_dmg_bonus_pct"],
        atk: float = DEFAULT_COMBAT["atk"],
        def_stat: float = DEFAULT_COMBAT["def_stat"],
        mode: str = DEFAULT_COMBAT["mode"],
        horizon_turns: int = DEFAULT_COMBAT["horizon_turns"],
        custom_weights: dict | None = None,
        time_limit_ms: int = DEFAULT_COMBAT["time_limit_ms"],
    ) -> None:
        self.stop_background_search()
        with self.lock:
            self.cfg = g.Config()
            self.cfg.initial_etched_memory = int(initial_em)
            self.cfg.has_mirror = (initial_em > 50) if has_mirror is None else bool(has_mirror or initial_em > 50)
            self.cfg.has_e2 = bool(has_e2)
            self.cfg.init_base_tentacle_dmg = float(base_tentacle_dmg)
            self.cfg.tentacle_dmg_bonus_pct = float(tentacle_dmg_bonus_pct)
            self.cfg.atk = float(atk)
            self.cfg.def_stat = float(def_stat)

            self.mode = mode
            self.horizon_turns = max(1, min(6, int(horizon_turns)))
            self.custom_weights = custom_weights or {}
            self.time_limit_ms = int(time_limit_ms)

            self.state = g.create_initial_state(self.cfg)
            self.phase = "awaiting_turn_draw"
            self.pending_meta = {}
            self.total_dmg = 0.0
            self.total_hits = 0
            self.total_shield = 0.0
            self.total_atk_red = 0.0
            self.forbidden_count = 0
            self.turn_dmg = 0.0
            self.turn_log = []
            self.state_version += 1
            self.last_analysis = None
            self.last_error = None
            self._undo_stack.clear()

    def current_objective(self) -> g.ObjectiveSpec:
        return make_objective(self.mode, self.custom_weights, horizon_turns=self.horizon_turns)

    def submit_turn_draw(
            self,
            card_codes: list[str],
            r0_code: str | None = None,
            r1_code: str | None = None,
            runes: list[str] | None = None,
    ) -> None:
        self.stop_background_search()
        rune_codes = list(runes) if runes is not None else (
            [r0_code, r1_code] if (r0_code is not None and r1_code is not None) else [])
        with self.lock:
            if self.phase != "awaiting_turn_draw":
                raise RuntimeError(f"Cannot submit turn draw in phase={self.phase}")
            if int(self.state.turn) > 6:
                raise RuntimeError("Special form already ended (turn > 6)")
            if len(card_codes) < 4:
                raise ValueError("Turn start requires at least 4 Asterisms")
            if len(rune_codes) < 2:
                raise ValueError("Turn start requires at least 2 Runes")
            deck_cards, conjured = _split_draw_and_conjured(card_codes)
            parsed_runes = [_parse_rune_grant(rc) for rc in rune_codes]
            with self._txn():
                self.turn_dmg = 0.0
                self._grant_cards_and_runes(deck_cards, conjured, parsed_runes)
                self.state.asterisms_played_this_turn = 0
                self.state.e2_used_this_turn = False
                self.phase = "ready"
                self.last_analysis = None

    def play_action(self, action_str: str) -> dict:
        self.stop_background_search()
        with self.lock:
            if self.phase != "ready":
                raise RuntimeError(f"Cannot play action in phase={self.phase}")
            atype, param = parse_action_code(action_str)
            with self._txn():
                self.last_analysis = None

                if atype == g.ActionType.PlayAsterism:
                    cur_t = int(self.state.turn)
                    sr = g.play_asterism(self.state, self.cfg, param)
                    self.total_dmg += sr.total_dmg()
                    self.turn_dmg += sr.total_dmg()
                    self.total_shield += sr.shield_gained
                    self.total_atk_red += sr.enemy_atk_red
                    self.total_hits += int(sr.stars_surge_hits)
                    if sr.is_forbidden:
                        self.forbidden_count += 1
                    self.turn_log.append({
                        "turn": cur_t,
                        "event": f"PLAY {g.card_to_str(param)}",
                        "dmg": round(sr.total_dmg(), 2),
                        "hits": int(sr.stars_surge_hits),
                        "forbidden": bool(sr.is_forbidden),
                    })
                    if sr.turn_ended:
                        self.phase = "finished" if self.state.turn > self.horizon_turns else "awaiting_turn_draw"
                    return {"turn_ended": sr.turn_ended, "hits": int(sr.stars_surge_hits), "dmg": sr.total_dmg(), "phase": self.phase}

                tier = 0 if atype == g.ActionType.PlayRune0 else 5
                rune = g.Rune(param)
                g.pay_rune(self.state, rune, tier)
                self.turn_log.append({
                    "turn": int(self.state.turn),
                    "event": f"RUNE {g.rune_to_str(rune)}" + ("(0)" if tier == 0 else ""),
                    "dmg": 0.0,
                    "hits": 0,
                })

                if rune == g.Rune.Gleam:
                    g.apply_gleam(self.state)
                    self.phase = "ready"
                elif rune == g.Rune.Dim:
                    g.apply_dim(self.state)
                    self.phase = "ready"
                elif rune == g.Rune.Herald:
                    self.phase = "awaiting_herald"
                    self.pending_meta = {"options": [], "ranked": []}
                elif rune == g.Rune.Beckon:
                    self.phase = "awaiting_beckon"
                elif rune == g.Rune.Expand:
                    self.phase = "awaiting_expand"
                elif rune == g.Rune.Alter:
                    self.phase = "awaiting_alter"
                    hand_list = []
                    for cid in range(15):
                        for _ in range(self.state.hand_ast[cid]):
                            hand_list.append(g.card_to_str(cid))
                    self.pending_meta = {"source_cards": hand_list}
                elif rune == g.Rune.Recast:
                    aftershock = g.clear_for_recast_before_refill(self.state)
                    self.phase = "awaiting_recast"
                    self.pending_meta = {"aftershock_em": int(aftershock)}
                return {"phase": self.phase}

    def rank_herald_options(self, opt_codes: list[str]) -> list[dict]:
        self.stop_background_search()
        if len(opt_codes) != 3 or len(set(opt_codes)) != 3:
            raise ValueError("Herald requires 3 distinct Rune codes")
        runes = [g.str_to_rune(c) for c in opt_codes]
        with self.lock:
            if self.phase != "awaiting_herald":
                raise RuntimeError("Not awaiting Herald")
            s_copy = self.state.copy()
            cfg_copy = self.cfg
            obj = self.current_objective()
            opts = g.SearchOptions()
            opts.time_limit_ms = min(self.time_limit_ms, 1500)
            opts.process_priority = self.process_priority

        self.cancel_token.reset()
        ranked = self._solve("rank_herald_choices", s_copy, runes, cfg_copy, obj, opts, self.cancel_token)
        out = [
            {
                "rune": g.rune_to_str(g.Rune(ae.action.param)),
                "score": ae.eval.score,
                "total_dmg": ae.eval.total_dmg,
                "turn_hits": ae.eval.turn_hits,
                "prob_15_hits": ae.eval.prob_15_hits,
            }
            for ae in ranked
        ]
        with self.lock:
            self.pending_meta = {"options": [g.rune_to_str(r) for r in runes], "ranked": out}
        return out

    def resolve_herald(self, chosen_code: str) -> None:
        self.stop_background_search()
        r = g.str_to_rune(chosen_code)
        with self.lock:
            if self.phase != "awaiting_herald":
                raise RuntimeError("Not awaiting Herald")
            with self._txn():
                g.apply_herald_choice(self.state, r)
                self.turn_log.append({"turn": int(self.state.turn), "event": f"HERALD PICK -> {g.rune_to_str(r)}(0)", "dmg": 0.0, "hits": 0})
                self.phase = "ready"
                self.pending_meta = {}
                self.last_analysis = None

    def resolve_beckon(self, card_codes: list[str]) -> None:
        self.stop_background_search()
        if len(card_codes) < 2:
            raise ValueError("Beckon draws at least 2 Asterisms")
        deck_cards, conjured = _split_draw_and_conjured(card_codes)
        with self.lock:
            if self.phase != "awaiting_beckon":
                raise RuntimeError("Not awaiting Beckon")
            with self._txn():
                self._grant_cards_and_runes(deck_cards, conjured, [])
                self.phase = "ready"
                self.pending_meta = {}
                self.last_analysis = None

    def resolve_expand(self, rune_codes: list[str]) -> None:
        self.stop_background_search()
        if len(rune_codes) < 3:
            raise ValueError("Expand requires at least 3 Runes")
        parsed_runes = [_parse_rune_grant(r) for r in rune_codes]
        if len({r for r, _ in parsed_runes[:3]}) != 3:
            raise ValueError("Expand requires 3 distinct base Runes")
        with self.lock:
            if self.phase != "awaiting_expand":
                raise RuntimeError("Not awaiting Expand")
            with self._txn():
                self._grant_cards_and_runes([], [], parsed_runes)
                self.phase = "ready"
                self.pending_meta = {}
                self.last_analysis = None

    def resolve_alter(self, new_card_codes: list[str]) -> None:
        self.stop_background_search()
        hist = [0] * 15
        for c in new_card_codes:
            hist[g.str_to_card(c)] += 1
        with self.lock:
            if self.phase != "awaiting_alter":
                raise RuntimeError("Not awaiting Alter")
            with self._txn():
                g.apply_alter_manual(self.state, hist)
                self.phase = "ready"
                self.pending_meta = {}
                self.last_analysis = None

    def resolve_recast(
            self,
            card_codes: list[str],
            r0_code: str | None = None,
            r1_code: str | None = None,
            runes: list[str] | None = None,
    ) -> None:
        self.stop_background_search()
        rune_codes = list(runes) if runes is not None else (
            [r0_code, r1_code] if (r0_code is not None and r1_code is not None) else [])
        if len(card_codes) < 4:
            raise ValueError("Recast draws at least 4 Asterisms")
        if len(rune_codes) < 2:
            raise ValueError("Recast generates at least 2 Runes")
        deck_cards, conjured = _split_draw_and_conjured(card_codes)
        parsed_runes = [_parse_rune_grant(rc) for rc in rune_codes]
        if parsed_runes[0][0] == parsed_runes[1][0]:
            raise ValueError("Recast generates 2 distinct Runes")
        with self.lock:
            if self.phase != "awaiting_recast":
                raise RuntimeError("Not awaiting Recast")
            with self._txn():
                self._grant_cards_and_runes(deck_cards, conjured, parsed_runes)
                self.phase = "ready"
                self.pending_meta = {}
                self.last_analysis = None

    def start_background_analysis(self, time_limit_ms: int | None = None, bypass_cache: bool = False) -> dict:
        self.stop_background_search()
        with self.lock:
            if self.phase != "ready":
                raise RuntimeError(f"Analyze requires phase=ready (current={self.phase})")
            self._search_gen += 1
            gen = self._search_gen
            s_copy = self.state.copy()
            cfg_copy = self.cfg
            obj = self.current_objective()
            t_ms = int(time_limit_ms if time_limit_ms is not None else self.time_limit_ms)
            self.searching = True
            self.last_error = None
            self.cancel_token.reset()

        cached = None if bypass_cache else self.cache.lookup(s_copy, cfg_copy, obj)
        if cached is not None:
            cached["continuing"] = True
            with self.lock:
                if gen == self._search_gen:
                    self.last_analysis = cached

        def _worker() -> None:
            try:
                if cached is None and t_ms > 250:
                    fast_opts = g.SearchOptions()
                    fast_opts.time_limit_ms = 120
                    fast_opts.max_pass = 1
                    fast_opts.want_pv = True            # a scout that solves the turn exactly is the final answer: it needs its lines
                    fast_opts.recast_root_samples = 16
                    fast_opts.process_priority = self.process_priority
                    r_fast = self._solve("analyze", s_copy, cfg_copy, obj, fast_opts, self.cancel_token)
                    with self.lock:
                        if gen != self._search_gen:
                            return
                        if r_fast.ranked_actions:
                            self.last_analysis = {
                                "source": "live_scout",
                                "completed_pass": r_fast.completed_pass,
                                "exact_turn_solved": r_fast.exact_turn_solved,
                                "cancelled": r_fast.cancelled,
                                "nodes_visited": r_fast.nodes_visited,
                                "tt_hits": r_fast.tt_hits,
                                "elapsed_ms": round(r_fast.elapsed_ms, 1),
                                "continuing": not r_fast.exact_turn_solved,
                                "ranked": _res_to_ranked(r_fast),
                            }
                    if r_fast.exact_turn_solved and not r_fast.cancelled and r_fast.ranked_actions:
                        self.cache.store(s_copy, cfg_copy, obj, r_fast)       # exact is exact: worth keeping
                    if r_fast.exact_turn_solved or r_fast.cancelled:
                        return

                deep_opts = g.SearchOptions()
                deep_opts.time_limit_ms = t_ms
                deep_opts.max_pass = 3
                deep_opts.want_pv = True
                deep_opts.recast_root_samples = 128 if t_ms >= 5000 else (64 if t_ms >= 1500 else 32)
                deep_opts.process_priority = self.process_priority

                r_deep = self._solve("analyze", s_copy, cfg_copy, obj, deep_opts, self.cancel_token)
                with self.lock:
                    if gen != self._search_gen:
                        return
                    if r_deep.ranked_actions:
                        self.last_analysis = {
                            "source": "book_refined" if cached is not None else "live_search",
                            "completed_pass": r_deep.completed_pass,
                            "exact_turn_solved": r_deep.exact_turn_solved,
                            "cancelled": r_deep.cancelled,
                            "nodes_visited": r_deep.nodes_visited,
                            "tt_hits": r_deep.tt_hits,
                            "elapsed_ms": round(r_deep.elapsed_ms, 1),
                            "continuing": False,
                            "ranked": _res_to_ranked(r_deep),
                        }
                if not r_deep.cancelled:
                    self.cache.store(s_copy, cfg_copy, obj, r_deep)
            except Exception as exc:            # a solver failure must not vanish silently
                traceback.print_exc()
                with self.lock:
                    if gen == self._search_gen:
                        self.last_error = f"{type(exc).__name__}: {exc}"
            finally:
                with self.lock:
                    if gen == self._search_gen:
                        self.searching = False

        th = threading.Thread(target=_worker, daemon=True)
        with self.lock:
            self._search_thread = th
        th.start()
        return self.snapshot_dict()

    def analyze_current(self, time_limit_ms: int | None = None, bypass_cache: bool = False) -> dict:
        self.stop_background_search()
        with self.lock:
            if self.phase != "ready":
                raise RuntimeError(f"Analyze requires phase=ready (current={self.phase})")
            s_copy = self.state.copy()
            cfg_copy = self.cfg
            obj = self.current_objective()
            t_ms = int(time_limit_ms if time_limit_ms is not None else self.time_limit_ms)
            self.searching = True
            self.last_error = None

        try:
            if not bypass_cache:
                cached = self.cache.lookup(s_copy, cfg_copy, obj)
                if cached is not None and t_ms <= self.time_limit_ms:
                    with self.lock:
                        self.last_analysis = cached
                    return cached

            opts = g.SearchOptions()
            opts.time_limit_ms = t_ms
            opts.max_pass = 3
            opts.want_pv = True
            opts.recast_root_samples = 64 if t_ms >= 1500 else 32
            opts.process_priority = self.process_priority

            self.cancel_token.reset()
            res = self._solve("analyze", s_copy, cfg_copy, obj, opts, self.cancel_token)
            payload = {
                "source": "live_search",
                "completed_pass": res.completed_pass,
                "exact_turn_solved": res.exact_turn_solved,
                "cancelled": res.cancelled,
                "nodes_visited": res.nodes_visited,
                "tt_hits": res.tt_hits,
                "elapsed_ms": round(res.elapsed_ms, 1),
                "continuing": False,
                "ranked": _res_to_ranked(res),
            }
            if not res.cancelled:
                self.cache.store(s_copy, cfg_copy, obj, res)
            with self.lock:
                self.last_analysis = payload
            return payload
        finally:
            with self.lock:
                self.searching = False

    def apply_line(self, actions: list[str]) -> dict:
        """Play the steps of a recommended line one after another. Stops after the first step that needs input
        (Herald, Beckon, Expand, Alter, Recast) or when the turn ends; every step is its own undo entry."""
        played = 0
        for action in actions:
            self.play_action(action)
            played += 1
            with self.lock:
                if self.phase != "ready":
                    break
        with self.lock:
            return {"played": played, "phase": self.phase}

    def _candidate_previews(self) -> list[dict]:
        """With two cards in the Orbit the third decides the Pursuit: show what each hand card would do."""
        s = self.state
        if self.phase != "ready" or int(s.orbit_len) != 2:
            return []
        out = []
        for cid in range(15):
            if s.hand_ast[cid] > 0:
                trial = s.copy()
                res, bd = g.play_asterism_explained(trial, self.cfg, cid)
                out.append({
                    "card": g.card_to_str(cid), "hits": int(res.stars_surge_hits), "dmg": res.total_dmg(),
                    "forbidden": bool(res.is_forbidden),
                })
        return out

    def cancel_search(self) -> None:
        self.cancel_token.cancel()

    def export_json(self) -> str:
        with self.lock:
            s = self.state
            return json.dumps({
                "cfg": {
                    "atk": self.cfg.atk,
                    "def_stat": self.cfg.def_stat,
                    "init_base_tentacle_dmg": self.cfg.init_base_tentacle_dmg,
                    "tentacle_dmg_bonus_pct": self.cfg.tentacle_dmg_bonus_pct,
                    "initial_etched_memory": self.cfg.initial_etched_memory,
                    "has_mirror": self.cfg.has_mirror,
                    "has_e2": self.cfg.has_e2,
                },
                "mode": self.mode,
                "horizon_turns": self.horizon_turns,
                "custom_weights": self.custom_weights,
                "time_limit_ms": self.time_limit_ms,
                "phase": self.phase,
                "pending_meta": self.pending_meta,
                "state": {
                    "turn": int(s.turn),
                    "etched_memory": int(s.etched_memory),
                    "max_etched_memory": int(s.max_etched_memory),
                    "asterisms_played_this_turn": int(s.asterisms_played_this_turn),
                    "has_e2": bool(s.has_e2),
                    "e2_used_this_turn": bool(s.e2_used_this_turn),
                    "stars_surge_stacks": int(s.stars_surge_stacks),
                    "tentacle_pips": int(s.tentacle_pips),
                    "draw_hist": list(s.draw_hist),
                    "discard_hist": list(s.discard_hist),
                    "hand_ast": list(s.hand_ast),
                    "hand_rune_5": list(s.hand_rune_5),
                    "hand_rune_0": list(s.hand_rune_0),
                    "orbit_len": int(s.orbit_len),
                    "orbit_cards": list(s.orbit_cards),
                },
                "totals": {
                    "total_dmg": self.total_dmg,
                    "total_hits": self.total_hits,
                    "total_shield": self.total_shield,
                    "total_atk_red": self.total_atk_red,
                    "forbidden_count": self.forbidden_count,
                    "turn_dmg": self.turn_dmg,
                    "turn_log": self.turn_log,
                },
            }, indent=2)

    def import_json(self, raw_json: str) -> None:
        self.stop_background_search()
        data = json.loads(raw_json)

        # Parse and validate everything into locals first; the session is only touched once all of it is valid.
        cfg = g.Config()
        for k, v in data["cfg"].items():
            setattr(cfg, k, v)
        mode = data.get("mode", "dmg")
        horizon_turns = int(data.get("horizon_turns", 6))
        custom_weights = data.get("custom_weights", {})
        time_limit_ms = int(data.get("time_limit_ms", 2500))
        phase = data["phase"]
        pending_meta = data.get("pending_meta", {})

        sd = data["state"]
        s = g.GameState()
        s.turn = sd["turn"]
        s.etched_memory = sd["etched_memory"]
        s.max_etched_memory = sd["max_etched_memory"]
        s.asterisms_played_this_turn = sd["asterisms_played_this_turn"]
        s.has_e2 = sd["has_e2"]
        s.e2_used_this_turn = sd["e2_used_this_turn"]
        s.stars_surge_stacks = sd["stars_surge_stacks"]
        s.tentacle_pips = sd["tentacle_pips"]
        s.draw_hist = sd["draw_hist"]
        s.discard_hist = sd["discard_hist"]
        s.hand_ast = sd["hand_ast"]
        s.hand_rune_5 = sd["hand_rune_5"]
        s.hand_rune_0 = sd["hand_rune_0"]
        s.orbit_len = sd["orbit_len"]
        s.orbit_cards = sd["orbit_cards"]
        check_state_invariants(s, cfg, phase)

        tot = data["totals"]
        totals = {
            "total_dmg": tot["total_dmg"],
            "total_hits": tot["total_hits"],
            "total_shield": tot["total_shield"],
            "total_atk_red": tot["total_atk_red"],
            "forbidden_count": tot["forbidden_count"],
            "turn_dmg": tot["turn_dmg"],
            "turn_log": tot["turn_log"],
        }

        with self.lock:
            self.cfg = cfg
            self.mode = mode
            self.horizon_turns = horizon_turns
            self.custom_weights = custom_weights
            self.time_limit_ms = time_limit_ms
            self.phase = phase
            self.pending_meta = pending_meta
            self.state = s
            self.total_dmg = totals["total_dmg"]
            self.total_hits = totals["total_hits"]
            self.total_shield = totals["total_shield"]
            self.total_atk_red = totals["total_atk_red"]
            self.forbidden_count = totals["forbidden_count"]
            self.turn_dmg = totals["turn_dmg"]
            self.turn_log = totals["turn_log"]
            self.state_version += 1
            self.last_analysis = None
            self._undo_stack.clear()

    def snapshot_dict(self) -> dict:
        with self.lock:
            return {
                "phase": self.phase,
                "pending_meta": self.pending_meta,
                "mode": self.mode,
                "horizon_turns": int(self.horizon_turns),
                "time_limit_ms": self.time_limit_ms,
                "model_loaded": self.model_loaded,
                "searching": self.searching,
                "state_version": self.state_version,
                "analysis_version": self.analysis_version,
                "last_error": self.last_error,
                "can_undo": len(self._undo_stack) > 0,
                "cfg": {
                    "atk": self.cfg.atk,
                    "def_stat": self.cfg.def_stat,
                    "init_base_tentacle_dmg": self.cfg.init_base_tentacle_dmg,
                    "tentacle_dmg_bonus_pct": self.cfg.tentacle_dmg_bonus_pct,
                    "initial_etched_memory": int(self.cfg.initial_etched_memory),
                    "has_mirror": bool(self.cfg.has_mirror),
                    "has_e2": bool(self.cfg.has_e2),
                },
                "state": state_to_dict(self.state, self.cfg),
                "candidates": self._candidate_previews(),
                "totals": {
                    "total_dmg": round(self.total_dmg, 2),
                    "turn_dmg": round(self.turn_dmg, 2),
                    "total_hits": int(self.total_hits),
                    "forbidden_count": int(self.forbidden_count),
                    "total_shield": round(self.total_shield, 2),
                    "total_atk_red": round(self.total_atk_red, 2),
                },
                "turn_log": self.turn_log[-25:],
                "analysis": self.last_analysis,
            }