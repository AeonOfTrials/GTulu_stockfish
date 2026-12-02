# 2. Mathematical Formulation & Search Optimizations

## Compressed Markov State (`GameState`)
- Card ordering inside Hand, Draw Pile, and Discard Pile is irrelevant. The entire 45-card deck compresses into three `15`-element histograms (`3 Sets × 5 Brilliances`), plus `2 × 7` Rune counters (`5`-cost vs `0`-cost) and an ordered `Orbit[3]` array.
- Cumulative scaling stats (`Base_Tentacle_DMG` gains and `Stars_Surge_Buff`) are stored as exact integers (`tentacle_pips` in units of `0.01 × DEF` and `stars_surge_stacks` in units of `+2%`), avoiding floating-point drift in Zobrist Transposition Tables.

## Search Optimizations inside `ExpectimaxSolver`
1. **Herald 1D Fixed-Point Loop:** Because `Herald` can discover `Herald` at `0` cost, naive recursion creates an infinite loop (`Herald -> Herald -> ...`). Instead, the solver evaluates only the `6` non-Herald outcomes (`O(6)` instead of `105`) and solves the infinite re-roll probability via `16` iterations of the exact contraction mapping over all `35` triples (`(15/35)^16 < 2e-6` error).
2. **Exact Binomial `Alter` & Hypergeometric `Beckon`:** Groups identical cards in Hand (`Alter`) and enumerates exact unordered card pairs (`Beckon <= 120` pairs) at shallow stochastic depths.
3. **Pre-`Recast` Orbit Dominance:** Because `Recast` discards both Hand and Orbit into `discard_hist`, playing `2` Asterisms before `Recast` produces the identical post-Recast deck while gaining free `1× + 2×` Orbit effects and arming `E2`. `depth >= 1` branches prune `Recast` whenever `orbit_len < 2`.
4. **Common Random Numbers (CRN) & `stoch_depth` Tapering:** Sample budgets taper strictly by RNG depth (`stoch_depth`), not deterministic card plays, and `Recast` at `stoch_depth == 0` uses CRN so `PLAY -> PLAY -> RE` compares against immediate `RE` on identical refill draws.
5. **Dimensionless Stat Invariance:** Dividing all GTulu damage by `ATK` isolates `DEF`, `init_base_tentacle_dmg`, and `tentacle_dmg_bonus_pct` into two dimensionless ratios $(\tau, \delta)$, allowing one trained `ValueNet` to generalize across any user stat override.