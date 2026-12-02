from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from gtulu.config import DATA_DIR


class TrainingProcessManager:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.control_file = self.data_dir / "train_control.json"
        self.status_file = self.data_dir / "train_status.json"

        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._logs: deque[str] = deque(maxlen=300)
        self._last_exit_code: int | None = None

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def start(
        self,
        until: str | None = None,
        games: int = 80,
        samples_per_turn: int = 240,
        draws: int = 6,
        opening_hands: int = 15,
        threads: int | None = None,
        priority: str | None = None,
        break_every_min: float = 60.0,
        break_mins: float = 5.0,
    ) -> dict:
        if self.is_running():
            raise RuntimeError("Offline training is already running.")

        if until:
            from gtulu.offline_trainer import parse_deadline
            parse_deadline(until)  # Validates format & future time before spawning

        self.control_file.write_text("{}", encoding="utf-8")
        self.status_file.write_text(json.dumps({"state": "starting"}), encoding="utf-8")

        cmd = [
            sys.executable, "-u", "-m", "gtulu.offline_trainer",
            "--games", str(int(games)),
            "--samples-per-turn", str(int(samples_per_turn)),
            "--draws", str(int(draws)),
            "--opening-hands", str(int(opening_hands)),
            "--break-every-min", str(float(break_every_min)),
            "--break-mins", str(float(break_mins)),
            "--control-file", str(self.control_file),
            "--status-file", str(self.status_file),
        ]
        if until:
            cmd.extend(["--until", until])
        if threads is not None and int(threads) > 0:
            cmd.extend(["--threads", str(int(threads))])
        if priority:
            cmd.extend(["--priority", priority])

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )

        with self._lock:
            self._proc = proc
            self._last_exit_code = None
            self._logs.clear()
            self._logs.append(f"[Hub] Spawned pid={proc.pid}")

        def _reader() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                with self._lock:
                    self._logs.append(line.rstrip("\r\n"))
            code = proc.wait()
            with self._lock:
                self._last_exit_code = code
                self._logs.append(f"[Hub] Training process exited with code={code}")

        threading.Thread(target=_reader, daemon=True).start()
        return self.status()

    def send_command(self, cmd: str) -> None:
        if cmd not in ("stop", "skip_break"):
            raise ValueError("Unsupported training command")
        self.control_file.write_text(json.dumps({"cmd": cmd}), encoding="utf-8")

    def status(self) -> dict:
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            exit_code = self._last_exit_code if not running else None
            logs = list(self._logs)

        meta = {"state": "idle"}
        if self.status_file.exists():
            try:
                meta = json.loads(self.status_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        if not running and meta.get("state") == "active":
            meta["state"] = "idle"

        return {
            "running": running,
            "exit_code": exit_code,
            "meta": meta,
            "logs": logs[-120:],
        }