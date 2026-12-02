from __future__ import annotations

CHANGELOG: list[dict] = [
    {
        "version": "0.2.0",
        "date": "2026-12-02",
        "title": "Master Game Hub, Random Wallpapers & Search Symmetry Fixes",
        "highlights": [
            "Minecraft-inspired Master Menu with lowered sleek game buttons, bottom-middle build/compile metadata, and dedicated Changelog.",
            "Random non-repeating PNG background rotation from assets/backgrounds/ with image preloading, configurable timer, and monochrome fallback.",
            "Fixed Recast depth-taper asymmetry & added Common Random Numbers (CRN) so Orbit Asterisms + E2 always beat premature Recast.",
            "Added 1-6 Turn Horizon modes, Stockfish Book->Live continuous refinement, and intuitive color-coded Draw Pile tracker.",
            "Added Overnight Trainer with dd/mm/yyyy hh:mm deadlines, full-PC cores, hourly 5-min cooling breaks, SQLite Visual Analyzer, and DB Management.",
        ],
    },
    {
        "version": "0.1.0",
        "date": "2026-12-01",
        "title": "Core C++20 Engine, Expectimax Solver & Backward-Induction ValueNet",
        "highlights": [
            "Implemented exact 45-card histogram GameState, circular Z5 Brilliances, Orbit 1x/2x/3x triggers, and Stars Surge exact integer scaling.",
            "Built C++20 Expectimax solver with Zobrist Transposition Table, Herald 1D fixed-point loop, and Windows BELOW_NORMAL throttling.",
            "Added Turn 6 -> Turn 1 Backward-Induction ValueNet (32->64->64->4) with dimensionless ATK/DEF invariance and SQLite KnowledgeCache.",
        ],
    },
]