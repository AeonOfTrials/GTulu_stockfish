# 3. Offline Value Iteration & Overnight Scheduler

## Turn `6 → 1` Backward Dynamic Programming
At every Turn Boundary (after `Stars Surge` and `end_turn()`), Hand and Orbit are empty. Evaluating multi-turn play reduces to estimating expected future value from a clean boundary state:
1. **Turn 6 (Exact Ground Truth):** Zero future turns remain (`0.0` future value). C++ solves sampled Turn-6 states via Expectimax across `K` random opening hands to build exact targets for `Net_6`.
2. **Turns 5 → 1:** Stepping backward, Turn $t$ boundary states are solved using `Net_{t+1}` at Turn-End leaves, updating `Net_t`.
3. **Residual Parameterization:** Each `TinyMLP` (`32 → 64 → 64 → 4`, ReLU) predicts bounded residual corrections around `AnalyticalEvaluator` (`log` damage ratio, hit delta, normalized Shield/ATK-down deltas). Zero-initialized output weights reproduce the analytical physics model identically before training.
4. **Experience Replay:** Up to `8,000` samples per turn are merged in `data/ckpt_turn{1..6}.npz` across overnight rounds.

## Overnight Scheduler Features
- **`--until "dd/mm/yyyy hh:mm"`:** Loops rounds in small chunks until the target local timestamp, automatically utilizing all CPU cores (`os.cpu_count()`) at `normal` priority unless overridden.
- **Cooling Breaks (`--break-every-min 60 --break-mins 5`):** Pauses workers roughly every hour for thermal recovery, accepting non-blocking terminal commands (`stop` or `skip`) or UI control signals (`data/train_control.json`).