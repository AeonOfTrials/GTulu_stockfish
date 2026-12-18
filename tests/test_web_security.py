"""SEC-1: the local HTTP API must not be drivable from other web pages (CSRF) or via DNS rebinding."""
import http.client
import json
import socket
import threading

import pytest

from gtulu.config import PresetStore
from gtulu.session import CombatSession
from gtulu.web_ui import create_server


@pytest.fixture()
def app(tmp_path):
    bg = tmp_path / "bg"
    icons = tmp_path / "icons"
    bg.mkdir()
    icons.mkdir()
    presets = PresetStore(tmp_path / "presets.json")
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    srv = create_server("127.0.0.1", 0, session=sess, presets=presets, bg_dir=bg, icons_dir=icons)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield {"port": srv.server_address[1], "presets": presets, "bg": bg, "session": sess}
    finally:
        srv.shutdown()
        srv.server_close()


def call(app, method, path, body=None, headers=None, raw_body=None):
    h = {}
    if method == "POST":
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    h = {k: v for k, v in h.items() if v is not None}
    data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None))
    conn = http.client.HTTPConnection("127.0.0.1", app["port"], timeout=5)
    try:
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        return r.status, dict(r.getheaders()), r.read()
    finally:
        conn.close()


PRESET = {"name": "evil", "initial_em": 1}


def test_normal_same_origin_requests_still_work(app):
    origin = f"http://127.0.0.1:{app['port']}"
    assert call(app, "GET", "/api/state")[0] == 200
    assert call(app, "GET", "/api/state", headers={"Host": f"localhost:{app['port']}"})[0] == 200
    st, _, _ = call(app, "POST", "/api/presets/save", PRESET, headers={"Origin": origin})
    assert st == 200
    assert call(app, "POST", "/api/presets/save", {"name": "no origin header", "initial_em": 2})[0] == 200   # curl / tests


def test_post_from_a_foreign_origin_is_rejected(app):
    before = app["presets"].list_presets()
    st, _, body = call(app, "POST", "/api/presets/save", PRESET, headers={"Origin": "http://evil.example"})
    assert st == 403 and "error" in json.loads(body)
    assert call(app, "POST", "/api/db/clear_cache", headers={"Origin": "http://evil.example"})[0] == 403
    assert call(app, "POST", "/api/presets/save", PRESET, headers={"Origin": "null"})[0] == 403
    assert call(app, "POST", "/api/presets/save", PRESET, headers={"Origin": "http://127.0.0.1:1"})[0] == 403   # other port
    assert app["presets"].list_presets() == before


def test_cross_site_fetch_metadata_is_rejected(app):
    st, _, _ = call(app, "POST", "/api/presets/save", PRESET, headers={"Sec-Fetch-Site": "cross-site"})
    assert st == 403


def test_dns_rebinding_host_header_is_rejected(app):
    port = app["port"]
    assert call(app, "GET", "/api/export", headers={"Host": f"evil.example:{port}"})[0] == 403
    assert call(app, "GET", "/api/db/download", headers={"Host": f"evil.example:{port}"})[0] == 403
    assert call(app, "POST", "/api/presets/save", PRESET, headers={"Host": f"evil.example:{port}"})[0] == 403
    assert call(app, "GET", "/api/state", headers={"Host": "127.0.0.1:9"})[0] == 403        # wrong port


def test_post_must_be_json(app):
    before = app["presets"].list_presets()
    for ctype in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", None):
        st, _, _ = call(app, "POST", "/api/presets/save", raw_body=json.dumps(PRESET).encode(),
                        headers={"Content-Type": ctype})
        assert st == 415, ctype
    assert call(app, "POST", "/api/cancel", headers={"Content-Type": "application/json; charset=utf-8"})[0] == 200
    assert app["presets"].list_presets() == before


def test_background_upload_cannot_be_forged_cross_origin(app):
    import base64
    body = {"filename": "x.png", "data_b64": base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()}
    st, _, _ = call(app, "POST", "/api/assets/bg/upload", body, headers={"Origin": "http://evil.example"})
    assert st == 403 and not (app["bg"] / "x.png").exists()


def test_get_errors_come_back_as_json_not_a_dropped_connection(app):
    st, _, body = call(app, "GET", "/api/db/table?name=cache&limit=abc")
    assert st == 400 and "error" in json.loads(body)
    st, _, body = call(app, "GET", "/api/db/table?name=nope")
    assert st == 400 and "error" in json.loads(body)


def test_oversized_body_is_refused_up_front(app):
    conn = http.client.HTTPConnection("127.0.0.1", app["port"], timeout=5)
    conn.putrequest("POST", "/api/import")
    conn.putheader("Content-Type", "application/json")
    conn.putheader("Content-Length", str(10**9))
    conn.endheaders()
    assert conn.getresponse().status == 413
    conn.close()


def test_version_endpoint_sends_exactly_one_response(app):
    with socket.create_connection(("127.0.0.1", app["port"]), timeout=5) as s:
        s.sendall(f"GET /api/version HTTP/1.0\r\nHost: 127.0.0.1:{app['port']}\r\n\r\n".encode())
        raw = b""
        while chunk := s.recv(65536):
            raw += chunk
    assert raw.count(b"HTTP/1.0 200") == 1
    assert b"changelog" in raw


def test_security_headers(app):
    _, h, _ = call(app, "GET", "/api/state")
    assert h.get("X-Content-Type-Options") == "nosniff"
    assert h.get("Cache-Control") == "no-store"
    _, h, body = call(app, "GET", "/")
    assert b"GTulu-Stockfish" in body
    csp = h.get("Content-Security-Policy", "")
    assert "frame-ancestors 'none'" in csp and "connect-src 'self'" in csp and "object-src 'none'" in csp
    assert h.get("X-Frame-Options") == "DENY"


def test_rejected_post_body_is_read_before_the_connection_closes(tmp_path):
    """Answering early and closing with unread request data makes Windows reset the connection: the client then
    sees WinError 10053/10054 instead of the 4xx. So even a rejected POST must have its (small) body consumed first."""
    from http.server import ThreadingHTTPServer

    from gtulu.training_manager import TrainingProcessManager
    from gtulu.web_ui import make_handler

    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    base = make_handler(sess, TrainingProcessManager(tmp_path), PresetStore(tmp_path / "p.json"), tmp_path, tmp_path)
    consumed = []

    class Metered(base):
        def setup(self):
            super().setup()
            real, counter = self.rfile, {"n": 0}

            class Meter:                      # counts what the handler takes from the socket
                def read(self_, *a):
                    data = real.read(*a)
                    counter["n"] += len(data)
                    return data

                def readline(self_, *a):
                    data = real.readline(*a)
                    counter["n"] += len(data)
                    return data

                def __getattr__(self_, name):
                    return getattr(real, name)

            self._counter = counter
            self.rfile = Meter()

        def finish(self):
            consumed.append(self._counter["n"])
            super().finish()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Metered)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    try:
        for ctype, origin in (("text/plain", None), ("application/json", "http://evil.example")):
            body = json.dumps({"name": "x", "pad": "a" * 50_000}).encode()
            lines = [f"POST /api/presets/save HTTP/1.0", f"Host: 127.0.0.1:{port}", f"Content-Type: {ctype}",
                     f"Content-Length: {len(body)}"] + ([f"Origin: {origin}"] if origin else [])
            head = ("\r\n".join(lines) + "\r\n\r\n").encode()
            with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
                s.sendall(head + body)
                raw = b""
                while chunk := s.recv(65536):
                    raw += chunk
            assert raw.startswith((b"HTTP/1.0 415", b"HTTP/1.0 403")), raw[:60]
            assert consumed[-1] == len(head) + len(body), f"{ctype}/{origin}: body left unread"
    finally:
        srv.shutdown()
        srv.server_close()


def test_static_scripts_are_served_as_javascript_modules_need(app):
    for path in ("/static/js/ui.js", "/static/vendor/htm-preact.js", "/static/css/app.css"):
        st, h, body = call(app, "GET", path)
        assert st == 200 and body, path
        want = "text/css" if path.endswith(".css") else "text/javascript"
        assert h.get("Content-Type", "").startswith(want), (path, h.get("Content-Type"))
