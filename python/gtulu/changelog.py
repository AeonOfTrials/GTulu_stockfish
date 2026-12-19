from __future__ import annotations

APP_VERSION = "0.3.0"

CHANGELOG: list[dict] = [
    {
        "version": '0.3.0',
        "date": '2026-12-19',
        "title": 'Best line, principal variations & a Preact Live view',
        "highlights": [
            {
                "text": '**Added:** **Best line** in the Live Advisor: the recommended sequence (`A3 → A3 → GL (3 EM, E2) → A3 ⟳ 15 hits`) with expected damage, hits, `P(15)`, `P(12+)`, Etched Memory after the turn and the buff / Tentacle it leaves behind',
                "sub": [
                    '*Show math* explains every step: Orbit triggers, hit-count derivation (`3` + Brilliance + Set), per-hit multiplier, effective ATK, E2 discount and Aftershock',
                    '*Apply line* plays the steps until the game needs input (each step is its own undo entry); other lines show their difference to the best one, ties share a rank',
                    '★ / `#2` / `#3` markers on the hand and a hits / damage preview of every possible third Orbit card',
                ],
            },
            '**Added:** Engine: principal variations (`extract_pv`, stops at the first random outcome) and per-step breakdowns (`play_asterism_explained`) from the C++ search; lines are cached, and rows cached by earlier versions are completed on lookup',
            '**Improved:** The Live Advisor is rewritten on **Preact + htm** (vendored, offline, no build step): one store, typed API wrappers, components and an ES-module graph that the tests check',
            '**Added:** `29` tests (`106` total), among them `9` new browser tests and a check that every served script and module import resolves',
        ],
    },
    {
        "version": '0.2.5',
        "date": '2026-12-10',
        "title": 'Fixed-seed CRN benchmarking & overflow card/rune entry',
        "highlights": [
            {
                "text": '**Fixed:** Visual Analyzer baselines (`Greedy` & `Analytical`) now auto-populate whenever missing for the `(num_games, eval_seed)` suite instead of only on Round 1',
                "sub": [
                    'Locked training and Quick Benchmark (`20` games) to shared CRN `seed=2026` (`eval_seed` column migration in SQLite)',
                ],
            },
            '**Improved:** Visual Analyzer renders single-run baselines as full-width dashed reference lines, adds `ValueNet vs Analytical` gain readout, and keeps Strategy Mix readable across rounds',
            {
                "text": '**Added:** Overflow Asterisms & Runes entry directly in Live Advisor pickers and quick-text input with over-standard-deal hints and dashed overflow chips',
                "sub": [
                    '`Shift+Click` (or `(0)` suffix) adds a `0`-cost overflow Rune; `+Card` in text conjures extra copies outside the pile; saves allow `45..90` cards',
                ],
            },
        ],
    },
    {
        "version": '0.2.4',
        "date": '2026-12-06',
        "title": 'Transactional input, atomic saves, localhost hardening & a setup form bound to the live session',
        "highlights": [
            {
                "text": '**Fixed:** Transactional input: a rejected manual draw, Alter outcome or save file leaves the game, log and undo stack untouched',
                "sub": [
                    '`Alter` outcomes that keep a card in its Set are refused; imports are checked (45 cards, EM cap, Orbit) before anything changes',
                ],
            },
            '**Fixed:** Atomic saves: ValueNet (with a `.bak` of the previous model), replay buffers, loadouts and trainer files are written to a temp file and renamed; Windows sharing violations are retried',
            "**Fixed:** Localhost hardening: `Host`/`Origin`/`Content-Type` checks (v0.2.3's upload endpoints could be forged from any web page), 48 MB body cap, CSP and security headers; GET errors come back as JSON; `/api/version` no longer answers twice",
            '**Improved:** The setup form is bound to the running combat: shared defaults (EM 25, E2 on), a read-only setup pill, an *Unapplied changes* badge, Mirror ticked above 50 EM, and a confirmation before a combat in progress is discarded',
            '**Improved:** The board is redrawn only when the game state changes, so clicks no longer get lost while a search runs; pollers run one request at a time and pause in hidden tabs',
            '**Improved:** Toasts and dialogs replace `alert()`/`prompt()`; every dynamic string is escaped; card and rune pickers show copies left and enforce distinct runes; solver failures are reported instead of silent',
            '**Fixed:** Solver calls are serialized, the roadmap tether line ends at its card, README/doc links resolve, `LICENSE` holds the verbatim Apache-2.0 text with a `NOTICE`',
            '**Added:** 49 tests (76 total), including opt-in browser tests (`GTULU_UI_TESTS=1`)',
        ],
    },
    {
        "version": '0.2.3',
        "date": '2026-12-04',
        "title": '3D Changelog Roadmap, Assets Studio, DB Console & Mission-Control Trainer',
        "highlights": [
            {
                "text": '**Added:** Interactive **3D/2D Changelog Roadmap** (`changelog.js`) with *C²-smooth* S-curves, color-fulcrum blending, sharp Z-turns, pocket-fitting cards, and cursor-proximity blur',
                "sub": [
                    'Defaults to **2D Pan** focused on the latest release alongside a scrollable right-side timeline, with toggleable **Free 3D** orbit (`Left-Drag` orbit, `Middle-Drag` pan, `Wheel` zoom)',
                    'Added `--major` flag in `gtulu.release` and `zzz/` build script auto-discovery',
                ],
            },
            '**Added:** Dedicated **Assets Manager** workspace (`#viewAssets`) for live `.png` wallpaper upload/delete/marquee preview (`Set`/`×`), 33 custom icon slots, and full **Saved Loadout** create/edit',
            '**Improved:** Revamped **DB Management** into a Studio Console with storage bar, `T1–T6` replay gauges, paginated **Table Explorer**, upper-right floating row inspector, and Danger Zone confirmation modal',
            '**Improved:** Redesigned **Offline Training** into a Mission-Control layout (configuration hides during runs to showcase wallpapers, with bottom 3-pane `Config | Telemetry | Win32 CPU/RAM/Errors` dock and `BG: On/Off` toggle)',
            '**Fixed:** Viewport-clamped floating `[data-tip]` tooltips, hidden OS scrollbars, transparent bottom-left wallpaper timer with `↻`, solid Loadout/Spoiler cards, and **GitHub** Octocat header links',
        ],
    },
    {
        "version": '0.2.2',
        "date": '2026-12-03',
        "title": 'Automated Change Logger & Build Script Reorganization',
        "highlights": [
            {
                "text": '**Added:** Interactive change logger (`python -m gtulu.release`) with strict forward-only SemVer validation',
                "sub": [
                    'Automatically syncs anchored app versions across `pyproject.toml`, C++ `bindings.cpp`, and Web UI',
                    'Generates root `CHANGELOG.md` and renders **rich text** + nested bullets in the Web UI',
                ],
            },
            '**Changed:** Moved `build.ps1` and `build_and_test.ps1` into `zzz/` with automatic path discovery via `--build` and `--test`',
        ],
    },
    {
        "version": '0.2.1',
        "date": '2026-12-03',
        "title": 'Observatory Analyzer, Custom Icons & Title Screen Polish',
        "highlights": [
            'Overhauled Visual Analyzer into a Celestial Observatory layout: full-width Hero Learning Curve, Metric Switchers (Mean/Median/P90/15-Hits & RMSE/Residual/Samples), E2 & Turn filters, Action Heatmap, Auto-Insights, and floating HUD tooltips.',
            'Added a hideable Legend & Policy Field Guide explaining Greedy, Analytical, and ValueNet assumptions plus interactive series toggles.',
            'Added Custom UI Icons system in assets/icons/ (33 customizable SVG/PNG/WEBP/ICO slots + favicon) with automatic emoji fallback and assets/icons/ICONS.md reference.',
            "Added top-middle 'Disclaimer & Scope' link on the Master Title Screen opening a built-in Markdown reader for README.md, LICENSE, ICONS.md, and docs/.",
            'Fixed CSS stacking order so rotating PNG wallpapers render cleanly beneath the scrim, removed the frosted box behind the semi-transparent title font, and eliminated the Master Menu ghost scrollbar.',
        ],
    },
    {
        "version": '0.2.0',
        "date": '2026-12-02',
        "title": 'Master Game Hub, Random Wallpapers & Search Symmetry Fixes',
        "highlights": [
            'Minecraft-inspired Master Menu with lowered sleek game buttons, bottom-middle build/compile metadata, and dedicated Changelog.',
            'Random non-repeating PNG background rotation from assets/backgrounds/ with image preloading, configurable timer, and monochrome fallback.',
            'Fixed Recast depth-taper asymmetry & added Common Random Numbers (CRN) so Orbit Asterisms + E2 always beat premature Recast.',
            'Added 1-6 Turn Horizon modes, Stockfish Book->Live continuous refinement, and intuitive color-coded Draw Pile tracker.',
            'Added Overnight Trainer with dd/mm/yyyy hh:mm deadlines, full-PC cores, hourly 5-min cooling breaks, SQLite Visual Analyzer, and DB Management.',
        ],
    },
    {
        "version": '0.1.0',
        "date": '2026-12-01',
        "title": 'Core C++20 Engine, Expectimax Solver & Backward-Induction ValueNet',
        "highlights": [
            'Implemented exact 45-card histogram GameState, circular Z5 Brilliances, Orbit 1x/2x/3x triggers, and Stars Surge exact integer scaling.',
            'Built C++20 Expectimax solver with Zobrist Transposition Table, Herald 1D fixed-point loop, and Windows BELOW_NORMAL throttling.',
            'Added Turn 6 -> Turn 1 Backward-Induction ValueNet (32->64->64->4) with dimensionless ATK/DEF invariance and SQLite KnowledgeCache.',
        ],
    },
    {
        "version": '0.0.0',
        "date": 'xxxx-yy-zz',
        "title": 'Initial build',
        "highlights": [
            'First build and a dream.',
        ],
    },
]
