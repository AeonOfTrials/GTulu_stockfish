from __future__ import annotations

from gtulu.parser import parse_cards, parse_runes
from gtulu.session import CombatSession


def main() -> None:
    sess = CombatSession()
    print("GTulu-Stockfish CLI Advisor (type 'help' for commands)")
    print(f"ValueNet loaded: {sess.model_loaded}")

    while True:
        snap = sess.snapshot_dict()
        st = snap["state"]
        print(
            f"\n[Turn {st['turn']}/6 | Phase: {snap['phase']} | EM: {st['etched_memory']}/{st['max_etched_memory']} | "
            f"Orbit: {st['orbit']} | Hand: {st['hand_asterisms']} | Runes: {[r['label'] for r in st['hand_runes']]}]"
        )
        try:
            raw = input("gtulu> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not raw:
            continue

        parts = raw.split()
        cmd = parts[0].lower()

        try:
            if cmd in ("quit", "exit", "q"):
                break
            elif cmd == "help":
                print(
                    "Commands:\n"
                    "  new [em=25] [e2=1] [tent=0] [pct=0] [mode=dmg|hits] [ms=2500]\n"
                    "  draw A1 S2 P3 A4 | HE GL\n"
                    "  think [ms]          - analyze current ready state\n"
                    "  play <A1 | HE | ...>\n"
                    "  herald <R1 R2 R3>   - rank Herald 3 options\n"
                    "  pick <R>            - confirm Herald pick\n"
                    "  beckon <C1 C2> | expand <R1 R2 R3> | alter <C1..Cn> | recast <C1 C2 C3 C4 | R1 R2>\n"
                    "  undo | save <file> | load <file>"
                )
            elif cmd == "new":
                kw = {}
                for tok in parts[1:]:
                    k, v = tok.split("=")
                    if k == "em": kw["initial_em"] = int(v)
                    elif k == "e2": kw["has_e2"] = v in ("1", "true", "yes")
                    elif k == "tent": kw["base_tentacle_dmg"] = float(v)
                    elif k == "pct": kw["tentacle_dmg_bonus_pct"] = float(v)
                    elif k == "mode": kw["mode"] = v
                    elif k == "ms": kw["time_limit_ms"] = int(v)
                    elif k == "atk": kw["atk"] = float(v)
                    elif k == "def": kw["def_stat"] = float(v)
                sess.new_combat(**kw)
            elif cmd == "draw":
                body = raw[4:].strip()
                left, right = body.split("|")
                c_codes = [t.upper() for t in left.split()]
                r_codes = [t.upper() for t in right.split()]
                sess.submit_turn_draw(c_codes, r_codes[0], r_codes[1])
            elif cmd == "think":
                ms = int(parts[1]) if len(parts) > 1 else None
                res = sess.analyze_current(ms)
                print(f"({res['source']}, pass={res.get('completed_pass')}, {res.get('elapsed_ms', 0)}ms)")
                for i, row in enumerate(res["ranked"][:5], 1):
                    print(
                        f"  {i}. {row['action']:12s} | 6T DMG: {row['total_dmg']:10,.0f} | "
                        f"T-DMG: {row['turn_dmg']:8,.0f} | T-Hits: {row['turn_hits']:5.2f} | "
                        f"P(15): {row['prob_15_hits']*100:5.1f}% | EndEM: {row['end_em']:.1f}"
                    )
            elif cmd == "play":
                sess.play_action(" ".join(parts[1:]))
            elif cmd == "herald":
                ranked = sess.rank_herald_options([p.upper() for p in parts[1:4]])
                for i, r in enumerate(ranked, 1):
                    print(f"  {i}. {r['rune']} (6T DMG: {r['total_dmg']:,.0f}, Hits: {r['turn_hits']:.2f}, P15: {r['prob_15_hits']*100:.1f}%)")
            elif cmd == "pick":
                sess.resolve_herald(parts[1])
            elif cmd == "beckon":
                sess.resolve_beckon(parts[1:3])
            elif cmd == "expand":
                sess.resolve_expand(parts[1:4])
            elif cmd == "alter":
                sess.resolve_alter(parts[1:])
            elif cmd == "recast":
                body = raw[6:].strip()
                left, right = body.split("|")
                sess.resolve_recast(left.split(), *right.split())
            elif cmd == "undo":
                print("Undone." if sess.undo() else "Nothing to undo.")
            elif cmd == "save":
                with open(parts[1], "w", encoding="utf-8") as f:
                    f.write(sess.export_json())
                print("Saved.")
            elif cmd == "load":
                with open(parts[1], "r", encoding="utf-8") as f:
                    sess.import_json(f.read())
                print("Loaded.")
            else:
                print("Unknown command. Type 'help'.")
        except Exception as exc:
            print(f"Error: {exc}")


if __name__ == "__main__":
    main()