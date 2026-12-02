from __future__ import annotations

import gtulu as g


def parse_cards(tokens: list[str] | str) -> list[int]:
    if isinstance(tokens, str):
        parts = [p.strip() for p in tokens.replace(",", " ").split() if p.strip()]
    else:
        parts = [str(p).strip() for p in tokens if str(p).strip()]
    return [g.str_to_card(p) for p in parts]


def parse_runes(tokens: list[str] | str) -> list[g.Rune]:
    if isinstance(tokens, str):
        parts = [p.strip() for p in tokens.replace(",", " ").split() if p.strip()]
    else:
        parts = [str(p).strip() for p in tokens if str(p).strip()]
    return [g.str_to_rune(p) for p in parts]


def parse_action_code(code: str) -> tuple[g.ActionType, int]:
    s = code.strip().upper()
    if s.startswith("PLAY "):
        s = s[5:].strip()
        return g.ActionType.PlayAsterism, g.str_to_card(s)
    if s.startswith("RUNE "):
        s = s[5:].strip()
        is_zero = s.endswith("(0)") or s.endswith("0")
        r_str = s[:-3] if s.endswith("(0)") else (s[:-1] if s.endswith("0") else s)
        return (g.ActionType.PlayRune0 if is_zero else g.ActionType.PlayRune5), int(g.str_to_rune(r_str))

    if len(s) == 2 and s[0] in ("A", "S", "P") and s[1] in "12345":
        return g.ActionType.PlayAsterism, g.str_to_card(s)
    is_zero = s.endswith("(0)") or s.endswith("0")
    r_str = s[:-3] if s.endswith("(0)") else (s[:-1] if s.endswith("0") else s)
    return (g.ActionType.PlayRune0 if is_zero else g.ActionType.PlayRune5), int(g.str_to_rune(r_str))


def state_to_dict(s: g.GameState, cfg: g.Config) -> dict:
    hand_ast = []
    for cid in range(15):
        for _ in range(s.hand_ast[cid]):
            hand_ast.append(g.card_to_str(cid))

    runes = []
    for r in range(7):
        r_obj = g.Rune(r)
        r_name = g.rune_to_str(r_obj)
        for _ in range(s.hand_rune_0[r]):
            runes.append({"code": r_name, "cost_tier": 0, "effective_cost": 0, "affordable": True, "label": f"{r_name}(0)"})
        for _ in range(s.hand_rune_5[r]):
            eff = g.get_effective_rune_cost(s, r_obj, 5)
            runes.append({
                "code": r_name,
                "cost_tier": 5,
                "effective_cost": eff,
                "affordable": s.etched_memory >= eff,
                "label": f"{r_name}({eff})",
            })

    orbit = [g.card_to_str(s.orbit_cards[i]) for i in range(s.orbit_len)]
    draw_map = {g.card_to_str(c): int(s.draw_hist[c]) for c in range(15)}
    disc_map = {g.card_to_str(c): int(s.discard_hist[c]) for c in range(15)}
    hand_map = {g.card_to_str(c): int(s.hand_ast[c]) for c in range(15)}
    orbit_map = {g.card_to_str(c): 0 for c in range(15)}
    for oc in orbit:
        orbit_map[oc] += 1

    base_tent = cfg.init_base_tentacle_dmg + 0.01 * cfg.def_stat * s.tentacle_pips
    scaled_tent = base_tent * (1.0 + cfg.tentacle_dmg_bonus_pct)

    return {
        "turn": int(s.turn),
        "etched_memory": int(s.etched_memory),
        "max_etched_memory": int(s.max_etched_memory),
        "has_e2": bool(s.has_e2),
        "e2_used_this_turn": bool(s.e2_used_this_turn),
        "asterisms_played_this_turn": int(s.asterisms_played_this_turn),
        "e2_armed": bool(s.has_e2 and (not s.e2_used_this_turn) and s.asterisms_played_this_turn >= 2),
        "stars_surge_stacks": int(s.stars_surge_stacks),
        "stars_surge_buff_pct": float(s.stars_surge_stacks * 2.0),
        "tentacle_pips": int(s.tentacle_pips),
        "base_tentacle_dmg": round(base_tent, 4),
        "scaled_tentacle_dmg": round(scaled_tent, 4),
        "hand_asterisms": hand_ast,
        "hand_runes": runes,
        "orbit": orbit,
        "total_draw": int(s.total_draw()),
        "total_discard": int(s.total_discard()),
        "draw_hist": draw_map,
        "discard_hist": disc_map,
        "hand_hist": hand_map,
        "orbit_hist": orbit_map,
    }