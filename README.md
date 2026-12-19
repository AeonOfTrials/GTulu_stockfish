# GTulu — Godking (`GTulu-Stockfish`)

A standalone **C++20 Expectimax & Offline Value-Iteration Optimizer** for the **6-Turn Special Form** of *Tulu - Godking (`GTulu`)* in **Morimens**, paired with a Python orchestration layer and an offline-capable local web interface.

---

## Purpose & Restricted Scope

This project is a **non-commercial, fan-made mathematical modeling and decision-support tool** designed solely to simulate and optimize GTulu's Special Form turn loop:

- **In Scope:**
  - `45`-card Asterism deck tracking (`Antares`, `Scutum`, `Pleiades` × Brilliance `I–V`, circular $\mathbb{Z}_5$ arithmetic)
  - `Orbit` (`1× / 2× / 3×`) immediate effects & `Pursuit: Stars Surge` (`3–15` hit combinations & scaling bonuses)
  - All `7` Runes (`Alter`, `Gleam`, `Dim`, `Herald`, `Beckon`, `Expand`, `Recast`), `Aftershock`, and `Etched Memory` (`50` / `65` Mirror cap)
  - `Enlighten E2` (`-2` cost discount after `2` Asterisms + `0`-cost waiting rule)
  - Multi-turn damage & hit-count optimization across configurable **`1`–`6` Turn horizons**
- **Intentionally Out of Scope:**
  - Base-form cards, Exalt, Turn-6 exit hit scaling, other Enlightens, external team buffs/damage/Follow-ups, enemy DEF/crit/vulnerability multipliers, and target-count differences.
  - This tool performs **no memory reading, packet injection, automation, or game client modification**. All state is entered manually by the user or simulated synthetically.

---

## Disclaimers & Copyright Shielding

1. **Non-Affiliation & Intellectual Property:**
   - *Morimens* and all related characters, names, skills, and game concepts are the intellectual property of their respective creators/publishers, including B.I.A.V. Studio, Qookka Games, Alt Plus, and/or their rights holders. 
   - This project is an independent, unofficial analytical utility and is not affiliated with, endorsed by, or sponsored by the game's developers or publishers.
   - **No proprietary game assets, sprites, audio, binaries, or extracted game files are distributed in this repository.** Users may optionally place their own local artwork/icons in `assets/backgrounds/` and `assets/icons/` (excluded via `.gitignore`).
2. **AI-Assisted UI Disclosure:**
   - The web frontend (`python/gtulu/static/` — HTML, CSS, and browser JavaScript) and portions of project scaffolding were designed and written with **AI assistance**, as the author's expertise focuses on the domain specification, mathematical modeling, and optimization objectives rather than web UI design.
3. **No Warranty:**
   - Provided "AS IS" under the Apache License 2.0 (see [`LICENSE`](LICENSE)).

---

## Key Features

- **Live Play Advisor:** Stockfish-style auto-analysis (`Book Cache Hit → Live Deep Refinement`), clickable card/rune inputs, `Undo` / `Save` / `Load`, and live `45`-card hypergeometric Draw Pile tracking.
  - **Best line:** the recommended sequence of moves (e.g. `A3 → A3 → GL (3 EM, E2) → A3 ⟳ 15 hits`) with its expected damage, hits, `P(15)` and Etched Memory, a step-by-step *Show math* view, the alternative lines with their difference to the best one, ★ / #2 / #3 markers on your hand, a preview of the third Orbit card, and *Apply line* to play the recommended steps.
- **Overnight Offline Trainer:** Turn `6 → 1` Backward Dynamic Programming training a compact residual `ValueNet` (`32→64→64→4`), supporting exact `dd/mm/yyyy hh:mm` stop deadlines, full-CPU mode, and hourly 5-minute cooling breaks.
- **Visual Database Analyzer:** Built-in SVG charts tracking 6-turn damage progression, Set allocation (`Pleiades` vs `Antares` vs `Scutum`), Hit/Forbidden rates vs `Etched Memory`, and Bellman convergence.
- **Customizable Aesthetics:** Drop `.png` wallpapers into `assets/backgrounds/` for timed random transitions (or enjoy the monochrome dark fallback), and customize any UI icon in `assets/icons/` (see [`assets/icons/ICONS.md`](assets/icons/ICONS.md)).

---

## Quick Start (Windows 11)

### 1. Prerequisites
- Python `3.10+`
- CMake `3.20+` and a C++20 compiler (`MSVC` or `MinGW-w64`)

### 2. Build & Verify Tests
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install scikit-build-core pybind11 pytest numpy
pip install -e . --no-build-isolation
pytest -v
```
*(If using CLion's MinGW on Windows, prepend MinGW's `bin` to `$env:PATH` and set `$env:CMAKE_GENERATOR = "MinGW Makefiles"` before running `pip install -e .`.)*

### 3. Launch Master Hub (Web UI)
```powershell
python -m gtulu
```
Opens `http://127.0.0.1:8765` with **Master Title Menu**, **Live Advisor**, **Offline Training**, **Visual Analyzer**, and **DB Management**.

### 4. CLI Tools (Optional)
```powershell
# Overnight training until a specific date/time (uses all cores + hourly 5-min break)
python -m gtulu.offline_trainer --until "03/12/2026 07:30"

# Benchmark policies (Greedy vs Analytical vs ValueNet)
python -m gtulu.simulator --games 40 --em 25 --e2

# Fixed-seed replay solver
python -m gtulu.replay_solver --seed 42 --em 25 --e2
```

### Linux / macOS
Verified on Ubuntu 24.04 (GCC 13, Python 3.12, one-core machine: the build takes about a minute). macOS should work the same with the Xcode command-line tools (not tested).
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install scikit-build-core pybind11 pytest numpy cmake ninja
pip install -e . --no-build-isolation
pytest -v
python -m gtulu        # http://127.0.0.1:8765
```
The process-priority setting is ignored there and the CPU/RAM monitor in the Training view is Windows-only; everything else behaves the same.

---

## Documentation
See [`docs/`](docs/) for detailed technical explanations of the engine, search math, and offline training pipeline:
- [`docs/01_Architecture.md`](docs/01_Architecture.md)
- [`docs/02_math_and_search.md`](docs/02_math_and_search.md)
- [`docs/03_offline_training.md`](docs/03_offline_training.md)
- [`docs/04_project_structure_and_api.md`](docs/04_project_structure_and_api.md)

---