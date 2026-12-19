# 4. Repository Layout & Local HTTP API

## Folder Map
- `cpp/include/`, `cpp/src/` — C++20 game state, rules, Expectimax solver, ValueNet, multi-threaded trainer, and `pybind11` bindings.
- `python/gtulu/` — Python configuration (`config.py`), session/undo state machine (`session.py`), offline trainer (`offline_trainer.py`), subprocess supervisor (`training_manager.py`), CLI/replay/sim tools, and local web server (`web_ui.py`).
- `python/gtulu/static/` — Frontend: `index.html`, `css/app.css`, the Preact Live view (`js/app.js`, `js/core/`, `js/components/`, `js/views/`, vendored libraries in `vendor/`) and the classic scripts of the other views (`js/{api,ui,presets,train,analyzer,db,assets,changelog}.js`).
- `python/gtulu/lines.py` — turns engine results (principal variations, per-step breakdowns) into the dicts the UI and the cache use.
- `assets/backgrounds/` — Optional user `.png` wallpapers (monochrome fallback if empty).
- `assets/icons/` — Optional custom UI icons (see `ICONS.md` for all 33 slots).
- `data/` — Runtime SQLite cache (`knowledge_cache.db`), trained weights (`value_model.bin`), replay buffers, and presets.
- `tests/` — Pytest suite verifying worked examples, solver invariants, training pipeline, and web APIs.

## Tweaking Objectives & Presets
Edit `OBJECTIVE_PRESETS` in `python/gtulu/config.py` to add or customize objective weights (`w_dmg`, `w_hits`, `w_shield`, `w_atk_red`). All Python changes take effect immediately without recompiling C++.
## Local HTTP API: who may talk to it
The hub binds to `127.0.0.1` and is meant to be driven only by its own pages. Every request is checked first (`web_ui.py::_guard`):
- **`Host`** must be `127.0.0.1`, `localhost` or `[::1]` with the server's port (blocks DNS-rebinding pages). With `--host 0.0.0.0` an IP literal is accepted as well.
- **`Sec-Fetch-Site: cross-site`** is refused, and a POST **`Origin`**, when present, must be this server's own origin (`null` is refused). Requests without an `Origin` (curl, tests) are fine.
- **POST bodies** must be `Content-Type: application/json` (a plain `text/plain` form post is the classic CSRF vector) and at most 48 MB.
- Responses carry `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Cache-Control: no-store`; the HTML page also gets a Content-Security-Policy (`connect-src 'self'`,
  `frame-ancestors 'none'`, `object-src 'none'`). Scripts still allow `'unsafe-inline'` because the UI uses inline
  handlers.
- Unhandled errors in a GET come back as a JSON 400/500 instead of a dropped connection. A rejected POST has its (small, <= 1 MB) body read first, because closing a socket with unread data makes Windows reset the connection and the client would lose the error reply.

## Best line: what `/api/state` carries
- `analysis.ranked[i]` (deep and scout searches alike): `action`, the objective `score`, expected `total_dmg` / `turn_dmg` / `turn_hits`, `prob_15_hits`, `end_em`, plus
  `rank` (tied lines share a rank), `tie` (within 0.1 % of the best score), `delta` / `delta_pct` (objective score vs the best line), `delta_dmg`, `exact` (solved without sampling) and
  `pv`, the principal variation: a list of steps `{action, kind: play | rune | chance, cost, e2, em_after, buff_after_pct, tentacle_after, ends_turn, math}`. A line stops at the first
  random outcome (Herald, Beckon, Expand, Alter, Recast) or at the end of the turn; `math` (Asterism steps) is the per-step breakdown the UI shows under *Show math*.
- `candidates`: with two cards in the Orbit, the hits and damage of each possible third card (computed on a copy of the state).
- `POST /api/apply_line {"actions": [...]}` plays the steps of a line one after another (each is its own undo entry) and stops when the game needs input or the turn ends.
