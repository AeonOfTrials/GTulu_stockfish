# 1. System Architecture (`C++20` + `pybind11` + `Python`)

The solver splits responsibilities cleanly so high-frequency search runs at native compiled speed while user-editable rules, UI, and training schedules remain accessible in Python:

- **C++20 Core (`cpp/` → `gtulu_cpp.pyd`):**
  - Implements exact rule transitions (`rules.cpp`), Zobrist Transposition Tables (`state.hpp`), Expectimax tree search (`search.cpp`), analytical & neural Turn-Boundary evaluation (`evaluator.cpp`, `value_net.cpp`), and multi-threaded self-play / Bellman target workers (`trainer.cpp`).
  - Releases the Python GIL (`py::gil_scoped_release`) during all heavy searches so the browser server stays responsive.
  - Enforces Windows process priority (`SetPriorityClass(BELOW_NORMAL_PRIORITY_CLASS)`) during live play so background searches do not compete with foreground games.
- **Python Orchestration (`python/gtulu/`):**
  - Manages combat sessions, undo snapshots, JSON save/load, SQLite WAL persistence (`KnowledgeCache`), NumPy Adam optimization (`offline_trainer.py`), isolated training subprocess supervision (`training_manager.py`), and a zero-dependency local HTTP server (`web_ui.py`).
- **Browser Frontend (`python/gtulu/static/`):**
  - Zero internet CDNs and **no build step**: every file is served from `static/`, the libraries are vendored in `static/vendor/`.
  - **Live Advisor** (`js/app.js` → `js/views/live.js`): a [Preact](https://preactjs.com) + [htm](https://github.com/developit/htm) view written as ES modules. `js/core/store.js` holds the one state object (last server snapshot, setup form, pending input) and every action that talks to the server (through the typed wrappers in `js/core/api.js`); `js/components/` holds the pieces (`cards.js` Orbit/Hand/Deck tracker, `setup.js`, `input.js`, `engine.js` best line, alternatives and the math view). Components only read the store; the rules stay in C++ and the view only displays what the engine returns.
  - The other views (hub, training, analyzer, DB, assets, changelog) are still classic scripts (`js/{api,ui,presets,train,analyzer,db,assets,changelog}.js`) and share a few globals; the Live view reaches them through `window` (`toast`, `confirmModal`, `iconHtml`) and they reach it through `window.liveView` (see `js/app.js`).