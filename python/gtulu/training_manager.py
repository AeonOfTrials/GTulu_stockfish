from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from gtulu.config import DATA_DIR
from gtulu.fsutil import atomic_write_text

if os.name == "nt":
    import ctypes
    from ctypes import wintypes


    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


    class _MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_uint64),
            ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64),
            ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64),
            ("ullAvailVirtual", ctypes.c_uint64),
            ("ullAvailExtendedVirtual", ctypes.c_uint64),
        ]


    class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]


class TrainingProcessManager:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.control_file = self.data_dir / "train_control.json"
        self.status_file = self.data_dir / "train_status.json"

        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._logs: deque[str] = deque(maxlen=350)
        self._errors: deque[str] = deque(maxlen=20)
        self._error_count = 0
        self._last_exit_code: int | None = None
        self._active_config: dict = {}
        self._started_at: float | None = None
        self._stop_requested = False
        self._prev_cpu_times: tuple[int, int, int] | None = None

    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def _sample_system_metrics(self, pid: int | None = None) -> dict:
        metrics = {
            "cpu_pct": None,
            "sys_ram_pct": None,
            "sys_ram_used_gb": None,
            "sys_ram_total_gb": None,
            "proc_ram_mb": None,
            "cpu_cores": os.cpu_count() or 1,
        }
        if os.name != "nt":
            return metrics

        try:
            k32 = ctypes.windll.kernel32
            # 1. System CPU% via GetSystemTimes delta
            idle_ft, kern_ft, user_ft = _FILETIME(), _FILETIME(), _FILETIME()
            if k32.GetSystemTimes(ctypes.byref(idle_ft), ctypes.byref(kern_ft), ctypes.byref(user_ft)):
                idle = (idle_ft.dwHighDateTime << 32) | idle_ft.dwLowDateTime
                kern = (kern_ft.dwHighDateTime << 32) | kern_ft.dwLowDateTime
                user = (user_ft.dwHighDateTime << 32) | user_ft.dwLowDateTime
                if self._prev_cpu_times is not None:
                    p_idle, p_kern, p_user = self._prev_cpu_times
                    d_idle = max(0, idle - p_idle)
                    d_tot = max(1, (kern - p_kern) + (user - p_user))
                    metrics["cpu_pct"] = round(max(0.0, min(100.0, 100.0 * (1.0 - d_idle / d_tot))), 1)
                self._prev_cpu_times = (idle, kern, user)

            # 2. System RAM via GlobalMemoryStatusEx
            mem = _MEMORYSTATUSEX()
            mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if k32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                tot_gb = mem.ullTotalPhys / (1024.0 ** 3)
                used_gb = (mem.ullTotalPhys - mem.ullAvailPhys) / (1024.0 ** 3)
                metrics["sys_ram_pct"] = int(mem.dwMemoryLoad)
                metrics["sys_ram_used_gb"] = round(used_gb, 2)
                metrics["sys_ram_total_gb"] = round(tot_gb, 2)

            # 3. Subprocess Working Set MB
            if pid:
                h_proc = k32.OpenProcess(0x1000, False, int(pid))
                if h_proc:
                    try:
                        pmc = _PROCESS_MEMORY_COUNTERS()
                        pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
                        if k32.K32GetProcessMemoryInfo(h_proc, ctypes.byref(pmc), pmc.cb):
                            metrics["proc_ram_mb"] = round(pmc.WorkingSetSize / (1024.0 ** 2), 1)
                    finally:
                        k32.CloseHandle(h_proc)
        except Exception:
            pass

        return metrics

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
            parse_deadline(until)

        resolved_threads = threads if (threads is not None and int(threads) > 0) else (
            (os.cpu_count() or 4) if until else 2)
        resolved_priority = priority or ("normal" if until else "below_normal")

        atomic_write_text(self.control_file, "{}")
        atomic_write_text(self.status_file, json.dumps({"state": "starting"}))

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
            self._error_count = 0
            self._errors.clear()
            self._logs.clear()
            self._started_at = time.time()
            self._stop_requested = False
            self._active_config = {
                "until": until or "Single Round",
                "games": int(games),
                "samples_per_turn": int(samples_per_turn),
                "draws": int(draws),
                "opening_hands": int(opening_hands),
                "threads": int(resolved_threads),
                "priority": resolved_priority,
                "break_every_min": float(break_every_min),
                "break_mins": float(break_mins),
                "started_iso": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
                "pid": proc.pid,
            }
            self._logs.append(f"[Hub] Spawned pid={proc.pid} | threads={resolved_threads} ({resolved_priority})")

        def _reader() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                txt = line.rstrip("\r\n")
                with self._lock:
                    self._logs.append(txt)
                    low = txt.lower()
                    if ("traceback" in low) or ("error:" in low) or ("exception" in low) or ("fatal" in low):
                        self._error_count += 1
                        self._errors.append(txt)
            code = proc.wait()
            with self._lock:
                self._last_exit_code = code
                self._stop_requested = False
                if code != 0:
                    self._error_count += 1
                    self._errors.append(f"Process exited with non-zero code={code}")
                self._logs.append(f"[Hub] Training process exited with code={code}")

        threading.Thread(target=_reader, daemon=True).start()
        return self.status()

    def send_command(self, cmd: str) -> None:
        if cmd not in ("stop", "skip_break"):
            raise ValueError("Unsupported training command")
        atomic_write_text(self.control_file, json.dumps({"cmd": cmd}))
        if cmd == "stop":
            with self._lock:
                self._stop_requested = True
                self._logs.append("[Hub] Stop Safely requested — cancelling active batch cleanly...")

    def status(self) -> dict:
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            pid = self._proc.pid if running and self._proc is not None else None
            exit_code = self._last_exit_code if not running else None
            logs = list(self._logs)
            cfg = dict(self._active_config)
            err_count = self._error_count
            recent_errors = list(self._errors)
            elapsed_sec = int(time.time() - self._started_at) if (running and self._started_at) else 0
            stop_requested = self._stop_requested and running

        meta = {"state": "idle"}
        if self.status_file.exists():
            try:
                meta = json.loads(self.status_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        if not running and meta.get("state") == "active":
            meta["state"] = "idle"

        sys_metrics = self._sample_system_metrics(pid)
        sys_metrics["error_count"] = err_count
        sys_metrics["recent_errors"] = recent_errors
        sys_metrics["elapsed_sec"] = elapsed_sec

        return {
            "running": running,
            "stop_requested": stop_requested,
            "exit_code": exit_code,
            "config": cfg,
            "meta": meta,
            "metrics": sys_metrics,
            "logs": logs[-150:],
        }