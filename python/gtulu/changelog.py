from __future__ import annotations

APP_VERSION = "0.2.3"

CHANGELOG: list[dict] = [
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
