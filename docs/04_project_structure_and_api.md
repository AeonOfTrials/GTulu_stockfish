# 4. Repository Layout & Local HTTP API

## Folder Map
- `cpp/include/`, `cpp/src/` — C++20 game state, rules, Expectimax solver, ValueNet, multi-threaded trainer, and `pybind11` bindings.
- `python/gtulu/` — Python configuration (`config.py`), session/undo state machine (`session.py`), offline trainer (`offline_trainer.py`), subprocess supervisor (`training_manager.py`), CLI/replay/sim tools, and local web server (`web_ui.py`).
- `python/gtulu/static/` — Modular frontend (`index.html`, `css/app.css`, `js/{api,live,train,analyzer}.js`).
- `assets/backgrounds/` — Optional user `.png` wallpapers (monochrome fallback if empty).
- `assets/icons/` — Optional custom UI icons (see `ICONS.md` for all 33 slots).
- `data/` — Runtime SQLite cache (`knowledge_cache.db`), trained weights (`value_model.bin`), replay buffers, and presets.
- `tests/` — Pytest suite verifying worked examples, solver invariants, training pipeline, and web APIs.

## Tweaking Objectives & Presets
Edit `OBJECTIVE_PRESETS` in `python/gtulu/config.py` to add or customize objective weights (`w_dmg`, `w_hits`, `w_shield`, `w_atk_red`). All Python changes take effect immediately without recompiling C++.