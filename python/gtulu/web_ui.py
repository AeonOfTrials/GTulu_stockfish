from __future__ import annotations

import base64
import ipaddress
import re
import argparse
import json
import mimetypes
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import gtulu as g
from gtulu.changelog import APP_VERSION, CHANGELOG
from gtulu.config import ASSETS_BG_DIR, ASSETS_ICONS_DIR, DEFAULT_COMBAT, ROOT_DIR, PresetStore
from gtulu.replay_solver import solve_fixed_seed
from gtulu.session import CombatSession
from gtulu.training_manager import TrainingProcessManager

STATIC_DIR = Path(__file__).resolve().parent / "static"
ICON_EXTS = (".svg", ".png", ".webp", ".ico")

# Browsers refuse ES-module scripts that are not served as JavaScript, and on Windows mimetypes reads the registry,
# which can say anything about .js: so the types of our own static files are fixed here.
STATIC_TYPES = {
    ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".ico": "image/x-icon",
    ".md": "text/markdown; charset=utf-8", ".txt": "text/plain; charset=utf-8",
}

MAX_BODY_BYTES = 48 * 1024 * 1024  # a 25 MB wallpaper upload is ~34 MB as base64 JSON
MAX_DRAIN_BYTES = 1024 * 1024      # a rejected POST's body is read (and dropped) up to this size, see _drain_body

# The UI still uses inline event handlers, hence 'unsafe-inline' for scripts (tighten with ARCH-1).
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)


def _split_host_port(netloc: str) -> tuple[str, int | None]:
    """'localhost:8765' -> ('localhost', 8765); '[::1]:8765' -> ('[::1]', 8765); 'host' -> ('host', None)."""
    netloc = netloc.strip()
    try:
        if netloc.startswith("["):
            host, _, rest = netloc.partition("]")
            host += "]"
            return host, (int(rest[1:]) if rest.startswith(":") and rest[1:] else None)
        if netloc.count(":") == 1:
            host, _, port = netloc.partition(":")
            return host, int(port)
    except ValueError:
        return netloc, -1
    return netloc, None


def _host_allowed(netloc: str, bind_host: str, port: int) -> bool:
    """Accept only the names this local app is meant to be reached by (blocks DNS-rebinding pages)."""
    host, host_port = _split_host_port(netloc)
    if (80 if host_port is None else host_port) != port:
        return False
    host = host.lower()
    wildcard = bind_host in ("", "0.0.0.0", "::")
    allowed = {"127.0.0.1", "localhost", "[::1]"}
    if not wildcard:
        allowed.add(bind_host.lower())
        allowed.add(f"[{bind_host.lower()}]")
    if host in allowed:
        return True
    if wildcard:  # LAN mode: an IP literal cannot come from a DNS-rebinding page (those need a DNS name)
        try:
            ipaddress.ip_address(host.strip("[]"))
            return True
        except ValueError:
            return False
    return False


def _same_origin(origin: str, host_header: str | None, bind_host: str, port: int) -> bool:
    parts = urllib.parse.urlsplit(origin)  # "null" (sandboxed / file:// pages) has no scheme -> rejected
    if parts.scheme != "http" or not parts.netloc or not _host_allowed(parts.netloc, bind_host, port):
        return False
    return host_header is None or parts.netloc.lower() == host_header.strip().lower()


def list_background_pngs(bg_dir: Path = ASSETS_BG_DIR) -> list[str]:
    bg_dir.mkdir(parents=True, exist_ok=True)
    return [
        p.name for p in sorted(bg_dir.iterdir(), key=lambda x: x.name.lower())
        if p.is_file() and p.suffix.lower() == ".png"
    ]


def list_custom_icons(icons_dir: Path = ASSETS_ICONS_DIR) -> dict[str, str]:
    icons_dir.mkdir(parents=True, exist_ok=True)
    priority = {ext: idx for idx, ext in enumerate(ICON_EXTS)}
    chosen: dict[str, tuple[int, str]] = {}
    for p in icons_dir.iterdir():
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in priority:
            continue
        stem = p.stem.lower()
        rank = priority[ext]
        if stem not in chosen or rank < chosen[stem][0]:
            chosen[stem] = (rank, f"/assets/icons/{urllib.parse.quote(p.name)}")
    return {k: v[1] for k, v in sorted(chosen.items())}


def make_handler(
    session: CombatSession,
    trainer_mgr: TrainingProcessManager,
    presets: PresetStore,
    bg_dir: Path = ASSETS_BG_DIR,
    icons_dir: Path = ASSETS_ICONS_DIR,
):
    static_root = STATIC_DIR.resolve()

    class GTuluHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")

        def _send_json(self, code: int, payload: Any) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self._security_headers()
            self.end_headers()
            self.wfile.write(raw)

        def _send_bytes(self, code: int, data: bytes, ctype: str, download_name: str | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            if download_name:
                self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
                self.send_header("Cache-Control", "no-store")
            self._security_headers()
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def _drain_body(self) -> None:
            """Read and drop a small request body before an early error reply.

            Closing a socket that still holds unread request data makes Windows send a TCP reset, and the client
            then loses the error response (WinError 10053 / 10054 instead of the 403 / 415)."""
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                return
            if not 0 < length <= MAX_DRAIN_BYTES:
                return
            try:
                self.connection.settimeout(2.0)  # a client that promises a body and never sends it must not hold the thread
                self.rfile.read(length)
            except OSError:
                pass

        def _guard(self, *, post: bool) -> bool:
            """SEC-1: only this app's own pages may talk to the local API. Sends the error response itself."""
            bind_host, port = self.server.server_address[:2]
            host_header = self.headers.get("Host")
            problem: tuple[int, str] | None = None
            if host_header is not None and not _host_allowed(host_header, bind_host, port):
                problem = (HTTPStatus.FORBIDDEN, "Host header not allowed (this is a local-only app)")
            elif self.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
                problem = (HTTPStatus.FORBIDDEN, "Cross-site requests are not allowed")
            elif post:
                origin = self.headers.get("Origin")
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if origin is not None and not _same_origin(origin, host_header, bind_host, port):
                    problem = (HTTPStatus.FORBIDDEN, "Cross-origin requests are not allowed")
                elif ctype != "application/json":
                    problem = (HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "POST bodies must be application/json")
            if problem is not None:
                if post:
                    self._drain_body()
                self._send_json(problem[0], {"error": problem[1]})
                return False
            return True

        def do_GET(self) -> None:
            if not self._guard(post=False):
                return
            try:
                self._handle_get()
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser went away mid-response
            except (ValueError, KeyError) as exc:  # bad query parameters
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"{type(exc).__name__}: {exc}"})

        def _handle_get(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/" or path == "/index.html":
                self._send_bytes(HTTPStatus.OK, (static_root / "index.html").read_bytes(),
                                 "text/html; charset=utf-8")
            elif path.startswith("/static/"):
                rel = urllib.parse.unquote(path[len("/static/"):]).lstrip("/")
                target = (static_root / rel).resolve()
                if target.is_relative_to(static_root) and target.is_file():
                    ctype = STATIC_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0]
                    self._send_bytes(HTTPStatus.OK, target.read_bytes(), ctype or "application/octet-stream")
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Static file not found"})
            elif path == "/api/state":
                self._send_json(HTTPStatus.OK, session.snapshot_dict())
            elif path == "/api/version":
                info = dict(g.engine_build_info()) \
                    if hasattr(g, "engine_build_info") \
                    else {"compile_date": "unknown",
                          "compile_time": ""}
                info["engine_version"] = info.get("version", APP_VERSION)
                info["version"] = APP_VERSION
                info["changelog"] = CHANGELOG
                self._send_json(HTTPStatus.OK, info)
            elif path == "/api/doc":
                rel = qs.get("path", ["README.md"])[0].replace("\\", "/").lstrip("/")
                allowed = {
                    "README.md": (ROOT_DIR / "README.md").resolve(),
                    "LICENSE": (ROOT_DIR / "LICENSE").resolve(),
                    "assets/icons/ICONS.md": (ROOT_DIR / "assets" / "icons" / "ICONS.md").resolve(),
                }
                docs_root = (ROOT_DIR / "docs").resolve()
                target = allowed.get(rel)
                if target is None and rel.startswith("docs/") and rel.lower().endswith(".md"):
                    cand = (ROOT_DIR / rel).resolve()
                    if cand.parent == docs_root:
                        target = cand

                if target is None:
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Document path not allowed"})
                elif not target.is_file():
                    self._send_json(HTTPStatus.OK, {
                        "path": rel,
                        "exists": False,
                        "content": f"# {rel} not found\n\nPlace `{rel}` in `{ROOT_DIR}` to display it here.",
                    })
                else:
                    self._send_json(HTTPStatus.OK, {
                        "path": rel,
                        "exists": True,
                        "content": target.read_text(encoding="utf-8", errors="replace"),
                    })
            elif path == "/api/analytics":
                e2_f = qs.get("e2", ["all"])[0]
                t_f = qs.get("turn", ["all"])[0]
                self._send_json(
                    HTTPStatus.OK,
                    session.cache.get_analytics_summary(session.model_path, e2_filter=e2_f, turn_filter=t_f),
                )
            elif path == "/api/db/inventory":
                self._send_json(HTTPStatus.OK, session.cache.get_db_inventory(session.model_path))
            elif path == "/api/db/table":
                tbl = qs.get("name", ["cache"])[0]
                lim = int(qs.get("limit", ["30"])[0])
                off = int(qs.get("offset", ["0"])[0])
                tf = qs.get("turn", ["all"])[0]
                stale = qs.get("stale", ["0"])[0] in ("1", "true")
                q = qs.get("q", [""])[0]
                self._send_json(
                    HTTPStatus.OK,
                    session.cache.browse_table(tbl, limit=lim, offset=off, turn_filter=tf, stale_only=stale, search=q),
                )
            elif path == "/api/db/download":
                dbp = session.cache.db_path
                if dbp.exists():
                    self._send_bytes(HTTPStatus.OK, dbp.read_bytes(), "application/octet-stream", dbp.name)
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Database not found"})
            elif path == "/api/model/download":
                mp = session.model_path
                if mp.exists():
                    self._send_bytes(HTTPStatus.OK, mp.read_bytes(), "application/octet-stream", mp.name)
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Model file not trained yet"})
            elif path == "/api/train/status":
                self._send_json(HTTPStatus.OK, trainer_mgr.status())
            elif path == "/api/presets":
                self._send_json(HTTPStatus.OK, {"presets": presets.list_presets()})
            elif path == "/api/backgrounds":
                pngs = list_background_pngs(bg_dir)
                self._send_json(HTTPStatus.OK, {
                    "dir": str(bg_dir),
                    "files": [f"/assets/bg/{urllib.parse.quote(name)}" for name in pngs],
                    "names": pngs,
                })
            elif path.startswith("/assets/bg/"):
                raw_name = urllib.parse.unquote(path[len("/assets/bg/"):])
                safe_name = Path(raw_name).name
                target = bg_dir / safe_name
                if safe_name.lower().endswith(".png") and target.is_file():
                    self._send_bytes(HTTPStatus.OK, target.read_bytes(), "image/png")
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Image not found"})
            elif path == "/api/icons":
                self._send_json(HTTPStatus.OK, {
                    "dir": str(icons_dir),
                    "icons": list_custom_icons(icons_dir),
                })
            elif path.startswith("/assets/icons/"):
                raw_name = urllib.parse.unquote(path[len("/assets/icons/"):])
                safe_name = Path(raw_name).name
                target = icons_dir / safe_name
                if target.suffix.lower() in ICON_EXTS and target.is_file():
                    ctype, _ = mimetypes.guess_type(str(target))
                    self._send_bytes(HTTPStatus.OK, target.read_bytes(), ctype or "image/png")
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Icon not found"})
            elif path == "/api/export":
                self._send_bytes(HTTPStatus.OK, session.export_json().encode("utf-8"),
                                 "application/json; charset=utf-8")
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            if not self._guard(post=True):
                return
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
                return
            if length < 0 or length > MAX_BODY_BYTES:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                                {"error": f"Request body too large (limit {MAX_BODY_BYTES // (1024 * 1024)} MB)"})
                return
            try:
                body = self._read_json()
                path = urllib.parse.urlparse(self.path).path

                if path == "/api/new":
                    d = DEFAULT_COMBAT
                    session.new_combat(
                        initial_em=body.get("initial_em", d["initial_em"]),
                        has_mirror=body.get("has_mirror"),
                        has_e2=body.get("has_e2", d["has_e2"]),
                        base_tentacle_dmg=body.get("base_tentacle_dmg", d["base_tentacle_dmg"]),
                        tentacle_dmg_bonus_pct=body.get("tentacle_dmg_bonus_pct", d["tentacle_dmg_bonus_pct"]),
                        atk=body.get("atk", d["atk"]),
                        def_stat=body.get("def_stat", d["def_stat"]),
                        mode=body.get("mode", d["mode"]),
                        horizon_turns=body.get("horizon_turns", d["horizon_turns"]),
                        custom_weights=body.get("custom_weights"),
                        time_limit_ms=body.get("time_limit_ms", d["time_limit_ms"]),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/draw_turn":
                    session.submit_turn_draw(
                        body["cards"],
                        body.get("r0"),
                        body.get("r1"),
                        runes=body.get("runes"),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/play":
                    res = session.play_action(body["action"])
                    self._send_json(HTTPStatus.OK, res)
                elif path == "/api/apply_line":
                    self._send_json(HTTPStatus.OK, session.apply_line(list(body["actions"])))
                elif path == "/api/rank_herald":
                    ranked = session.rank_herald_options(body["options"])
                    self._send_json(HTTPStatus.OK, {"ranked": ranked})
                elif path == "/api/resolve_herald":
                    session.resolve_herald(body["chosen"])
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/resolve_beckon":
                    session.resolve_beckon(body["cards"])
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/resolve_expand":
                    session.resolve_expand(body["runes"])
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/resolve_alter":
                    session.resolve_alter(body["cards"])
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/resolve_recast":
                    session.resolve_recast(
                        body["cards"],
                        body.get("r0"),
                        body.get("r1"),
                        runes=body.get("runes"),
                    )
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/analyze_start":
                    snap = session.start_background_analysis(
                        time_limit_ms=body.get("time_limit_ms"),
                        bypass_cache=bool(body.get("bypass_cache", False)),
                    )
                    self._send_json(HTTPStatus.OK, snap)
                elif path == "/api/analyze":
                    res = session.analyze_current(
                        time_limit_ms=body.get("time_limit_ms"),
                        bypass_cache=bool(body.get("bypass_cache", False)),
                    )
                    self._send_json(HTTPStatus.OK, res)
                elif path == "/api/cancel":
                    session.cancel_search()
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/undo":
                    self._send_json(HTTPStatus.OK, {"undone": session.undo()})
                elif path == "/api/reload_model":
                    loaded = session.reload_model()
                    self._send_json(HTTPStatus.OK, {"model_loaded": loaded})
                elif path == "/api/run_benchmark":
                    n = int(body.get("num_games", 16))
                    out = session.run_quick_benchmark(num_games=n)
                    self._send_json(HTTPStatus.OK, out)
                elif path == "/api/sim/replay":
                    out = solve_fixed_seed(
                        seed=int(body.get("seed", 42)),
                        initial_em=int(body.get("initial_em", 25)),
                        has_e2=bool(body.get("has_e2", True)),
                        base_tent=float(body.get("base_tentacle_dmg", 0.0)),
                        tent_pct=float(body.get("tentacle_dmg_bonus_pct", 0.0)),
                        mode=str(body.get("mode", "dmg")),
                        time_limit_ms=int(body.get("time_limit_ms", 400)),
                    )
                    self._send_json(HTTPStatus.OK, out)
                elif path == "/api/train/start":
                    st = trainer_mgr.start(
                        until=body.get("until") or None,
                        games=int(body.get("games", 80)),
                        samples_per_turn=int(body.get("samples_per_turn", 240)),
                        draws=int(body.get("draws", 6)),
                        opening_hands=int(body.get("opening_hands", 15)),
                        threads=body.get("threads"),
                        priority=body.get("priority") or None,
                        break_every_min=float(body.get("break_every_min", 60.0)),
                        break_mins=float(body.get("break_mins", 5.0)),
                    )
                    self._send_json(HTTPStatus.OK, st)
                elif path == "/api/train/command":
                    trainer_mgr.send_command(body["cmd"])
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/db/purge_stale":
                    deleted = session.cache.purge_stale_cache()
                    self._send_json(HTTPStatus.OK, {"deleted": deleted})
                elif path == "/api/db/clear_cache":
                    deleted = session.cache.clear_opening_cache()
                    self._send_json(HTTPStatus.OK, {"deleted": deleted})
                elif path == "/api/db/clear_history":
                    res = session.cache.clear_history()
                    self._send_json(HTTPStatus.OK, res)
                elif path == "/api/db/vacuum":
                    session.cache.vacuum()
                    self._send_json(HTTPStatus.OK, {"ok": True})
                elif path == "/api/db/delete_row":
                    ok = session.cache.delete_cache_row(body["zobrist_hex"], body["cfg_sig"])
                    self._send_json(HTTPStatus.OK, {"deleted": ok})
                elif path == "/api/db/clear_checkpoints":
                    deleted = session.cache.clear_replay_checkpoints()
                    self._send_json(HTTPStatus.OK, {"deleted": deleted})
                elif path == "/api/presets/save":
                    items = presets.save_preset(body)
                    self._send_json(HTTPStatus.OK, {"presets": items})
                elif path == "/api/presets/delete":
                    items = presets.delete_preset(body["name"])
                    self._send_json(HTTPStatus.OK, {"presets": items})
                elif path == "/api/assets/bg/upload":
                    fname = Path(str(body.get("filename", ""))).name
                    if not fname.lower().endswith(".png"):
                        raise ValueError("Background wallpaper must be a .png file")
                    b64 = str(body.get("data_b64", ""))
                    if "," in b64 and b64.startswith("data:"):
                        b64 = b64.split(",", 1)[1]
                    raw_bytes = base64.b64decode(b64, validate=True)
                    if len(raw_bytes) > 25 * 1024 * 1024:
                        raise ValueError("File exceeds 25 MB limit")
                    bg_dir.mkdir(parents=True, exist_ok=True)
                    (bg_dir / fname).write_bytes(raw_bytes)
                    self._send_json(HTTPStatus.OK, {"saved": fname})
                elif path == "/api/assets/bg/delete":
                    fname = Path(str(body.get("filename", ""))).name
                    target = (bg_dir / fname).resolve()
                    if target.parent == bg_dir.resolve() and target.is_file():
                        target.unlink()
                        self._send_json(HTTPStatus.OK, {"deleted": fname})
                    else:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Wallpaper not found"})
                elif path == "/api/assets/icon/upload":
                    slot = str(body.get("slot", "")).strip().lower()
                    if not re.match(r"^[a-z0-9_]{1,40}$", slot):
                        raise ValueError("Invalid icon slot name")
                    ext = Path(str(body.get("filename", "icon.png"))).suffix.lower()
                    if ext not in ICON_EXTS:
                        raise ValueError(f"Unsupported icon extension '{ext}'. Allowed: {ICON_EXTS}")
                    b64 = str(body.get("data_b64", ""))
                    if "," in b64 and b64.startswith("data:"):
                        b64 = b64.split(",", 1)[1]
                    raw_bytes = base64.b64decode(b64, validate=True)
                    if len(raw_bytes) > 5 * 1024 * 1024:
                        raise ValueError("Icon exceeds 5 MB limit")
                    icons_dir.mkdir(parents=True, exist_ok=True)
                    for old_ext in ICON_EXTS:
                        old_p = icons_dir / f"{slot}{old_ext}"
                        if old_p.is_file():
                            old_p.unlink()
                    dest = icons_dir / f"{slot}{ext}"
                    dest.write_bytes(raw_bytes)
                    self._send_json(HTTPStatus.OK, {"saved": dest.name, "slot": slot})
                elif path == "/api/assets/icon/delete":
                    slot = str(body.get("slot", "")).strip().lower()
                    if not re.match(r"^[a-z0-9_]{1,40}$", slot):
                        raise ValueError("Invalid icon slot name")
                    removed = []
                    for ext in ICON_EXTS:
                        p = icons_dir / f"{slot}{ext}"
                        if p.is_file():
                            p.unlink()
                            removed.append(p.name)
                    self._send_json(HTTPStatus.OK, {"deleted": removed, "slot": slot})
                elif path == "/api/import":
                    session.import_json(body["raw"])
                    self._send_json(HTTPStatus.OK, {"ok": True})
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown API endpoint"})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    return GTuluHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    session: CombatSession | None = None,
    trainer_mgr: TrainingProcessManager | None = None,
    presets: PresetStore | None = None,
    bg_dir: Path = ASSETS_BG_DIR,
    icons_dir: Path = ASSETS_ICONS_DIR,
) -> ThreadingHTTPServer:
    sess = session or CombatSession()
    tm = trainer_mgr or TrainingProcessManager(sess.cache.db_path.parent)
    ps = presets or PresetStore()
    return ThreadingHTTPServer((host, port), make_handler(sess, tm, ps, bg_dir, icons_dir))


def main() -> None:
    p = argparse.ArgumentParser(description="GTulu-Stockfish Master Hub")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()

    srv = create_server(args.host, args.port)
    url = f"http://{args.host}:{args.port}"
    print(f"GTulu-Stockfish Master Hub running at {url} (Ctrl+C to quit)")
    print(f"Drop .png wallpapers into: {ASSETS_BG_DIR}")
    print(f"Drop custom icons into:    {ASSETS_ICONS_DIR} (see ICONS.md)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()