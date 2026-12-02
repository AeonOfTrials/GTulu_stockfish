# 1. System Architecture (`C++20` + `pybind11` + `Python`)

The solver splits responsibilities cleanly so high-frequency search runs at native compiled speed while user-editable rules, UI, and training schedules remain accessible in Python:

- **C++20 Core (`cpp/` → `gtulu_cpp.pyd`):**
  - Implements exact rule transitions (`rules.cpp`), Zobrist Transposition Tables (`state.hpp`), Expectimax tree search (`search.cpp`), analytical & neural Turn-Boundary evaluation (`evaluator.cpp`, `value_net.cpp`), and multi-threaded self-play / Bellman target workers (`trainer.cpp`).
  - Releases the Python GIL (`py::gil_scoped_release`) during all heavy searches so the browser server stays responsive.
  - Enforces Windows process priority (`SetPriorityClass(BELOW_NORMAL_PRIORITY_CLASS)`) during live play so background searches do not compete with foreground games.
- **Python Orchestration (`python/gtulu/`):**
  - Manages combat sessions, undo snapshots, JSON save/load, SQLite WAL persistence (`KnowledgeCache`), NumPy Adam optimization (`offline_trainer.py`), isolated training subprocess supervision (`training_manager.py`), and a zero-dependency local HTTP server (`web_ui.py`).
- **Browser Frontend (`python/gtulu/static/`):**
  - Vanilla HTML/CSS/ES6 split across `index.html`, `css/app.css`, and `js/{api,live,train,analyzer}.js`. Uses zero external frameworks or internet CDNs.