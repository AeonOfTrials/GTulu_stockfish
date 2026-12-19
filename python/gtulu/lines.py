"""Turns engine search results into plain dicts for the UI and the cache (lines, per-step math, ties)."""
from __future__ import annotations

import gtulu as g

BRILLIANCE_KINDS = ("none", "consecutive", "same")
SET_KINDS = ("split", "mixed", "same")
TIE_EPS = 0.001  # lines whose score is within 0.1 % of the best one are shown as a tie


def breakdown_to_dict(bd: g.StepBreakdown) -> dict:
    out = {
        "card": g.card_to_str(bd.card),
        "slot": int(bd.slot),
        "orbit": {
            "mv": bd.orbit_mv, "atk": bd.orbit_atk, "dmg": bd.orbit_dmg,
            "atk_red": bd.orbit_atk_red, "pips": int(bd.orbit_pips),
        },
        "surge": None,
    }
    if bd.stars_surge:
        n = int(bd.hits)
        out["surge"] = {
            "cards": [g.card_to_str(c) for c in bd.orbit_cards],
            "n_antares": int(bd.n_antares), "n_scutum": int(bd.n_scutum), "n_pleiades": int(bd.n_pleiades),
            "brilliance_kind": BRILLIANCE_KINDS[int(bd.brilliance_kind)],
            "set_kind": SET_KINDS[int(bd.set_kind)],
            "base_hits": int(bd.base_hits), "brilliance_bonus": int(bd.brilliance_bonus),
            "set_bonus": int(bd.set_bonus), "hits": n,
            "base_mv": bd.base_mv,
            "buff_before_pct": round(bd.buff_before * 100.0, 4), "buff_after_pct": round(bd.buff_after * 100.0, 4),
            "eff_atk": bd.eff_atk, "scaled_tentacle": bd.scaled_tentacle,
            "dmg": bd.ss_dmg, "atk_red": bd.ss_atk_red, "shield": bd.ss_shield, "pips": int(bd.ss_pips),
            "hit_mv": list(bd.hit_mv)[:n], "hit_dmg": list(bd.hit_dmg)[:n],
        }
    return out


def step_to_dict(st: g.PVStep) -> dict:
    a = st.action
    kind = "chance" if st.chance else ("play" if a.type == g.ActionType.PlayAsterism else "rune")
    out = {
        "action": a.to_string(),
        "kind": kind,
        "cost": int(st.effective_cost),
        "e2": bool(st.e2_discount),
        "ends_turn": bool(st.ends_turn),
        "em_after": int(st.em_after),
        "buff_after_pct": round(st.buff_after * 100.0, 4),
        "tentacle_after": round(st.tentacle_after, 4),
    }
    if st.ends_turn:
        out["runes_left"] = int(st.runes_left)
        out["aftershock"] = int(st.aftershock)
    if st.has_breakdown:
        out["math"] = breakdown_to_dict(st.breakdown)
    return out


def ranked_to_dicts(res: g.SearchResult, tie_eps: float = TIE_EPS) -> list[dict]:
    rows = []
    for ae in res.ranked_actions:
        e = ae.eval
        rows.append({
            "action": ae.action.to_string(),
            "score": e.score,
            "total_dmg": e.total_dmg,
            "turn_dmg": e.turn_dmg,
            "turn_hits": e.turn_hits,
            "total_hits": e.total_hits,
            "prob_15_hits": e.prob_15_hits,
            "prob_12plus_hits": e.prob_12plus_hits,
            "end_em": e.end_em,
            "shield": e.shield,
            "atk_red": e.atk_red,
            "exact": bool(ae.exact),
            "pv": [step_to_dict(st) for st in ae.pv],
        })
    return complete_rows(rows, tie_eps)


def complete_rows(rows: list[dict], tie_eps: float = TIE_EPS) -> list[dict]:
    """Give every row what the UI expects: exact / pv (absent in rows cached before lines existed), rank, tie, deltas.

    `rows` must be ordered best first. Idempotent, so it is applied to fresh results and to cache hits alike."""
    if rows:
        best = rows[0]
        for i, r in enumerate(rows):
            r.setdefault("exact", False)
            r.setdefault("pv", [])
            # The lines are ranked by the objective's score, so that is what the delta measures (damage for Max DMG,
            # hits for Max hits); the plain damage difference travels along for tooltips.
            r["delta"] = r["score"] - best["score"]
            r["delta_pct"] = (100.0 * r["delta"] / abs(best["score"])) if best["score"] else 0.0
            r["delta_dmg"] = r["total_dmg"] - best["total_dmg"]
            r["tie"] = i > 0 and abs(r["score"] - best["score"]) <= tie_eps * max(1e-9, abs(best["score"]))
            r["rank"] = 1 if (i == 0 or r["tie"]) else i + 1
    return rows
