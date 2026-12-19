"""ARCH-1: everything the page loads must be served - the classic scripts, the styles and the whole ES-module graph
behind js/app.js (a renamed or mistyped import path only shows up in the browser otherwise)."""
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

import pytest

from gtulu.config import PresetStore
from gtulu.session import CombatSession
from gtulu.web_ui import create_server

# import {a, b} from './x.js'  /  import * as x from '../y.js'  /  export {a} from './z.js'  (also across lines)
FROM_RE = re.compile(r"""(?:^|[\n;])\s*(?:import|export)\s[^'"]*?\bfrom\s*['"]([^'"]+)['"]""")
BARE_IMPORT_RE = re.compile(r"""(?:^|[\n;])\s*import\s*['"]([^'"]+)['"]""")


@pytest.fixture()
def base(tmp_path):
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    srv = create_server("127.0.0.1", 0, session=sess, presets=PresetStore(tmp_path / "p.json"),
                        bg_dir=tmp_path, icons_dir=tmp_path)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}"
    finally:
        srv.shutdown()
        srv.server_close()


def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, "", ""


def test_every_file_index_html_references_is_served(base):
    status, _, page = fetch(base + "/")
    assert status == 200
    scripts = re.findall(r'<script[^>]*\ssrc="([^"]+)"', page)
    styles = re.findall(r'<link[^>]*rel="stylesheet"[^>]*href="([^"]+)"', page)
    assert "/static/js/app.js" in scripts and "/static/css/app.css" in styles
    assert "/static/js/live.js" not in scripts                       # replaced by the Preact view (js/views/live.js)
    for url in scripts + styles:
        status, ctype, body = fetch(urllib.parse.urljoin(base + "/", url))
        assert status == 200 and body, url
        assert ctype.startswith("text/css" if url.endswith(".css") else "text/javascript"), (url, ctype)


def test_the_module_graph_behind_app_js_resolves(base):
    seen, todo = set(), ["/static/js/app.js"]
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        status, ctype, source = fetch(base + path)
        assert status == 200, f"{path} is imported but not served"
        assert ctype.startswith("text/javascript"), (path, ctype)
        if path.startswith("/static/vendor/"):                       # vendored bundles are minified: no need to read them
            continue
        for spec in FROM_RE.findall(source) + BARE_IMPORT_RE.findall(source):
            assert spec.startswith((".", "/")), f"{path}: bare specifier '{spec}' cannot be resolved without an import map"
            todo.append(urllib.parse.urljoin(base + path, spec)[len(base):])
    assert {"/static/js/views/live.js", "/static/js/core/store.js", "/static/js/components/engine.js",
            "/static/vendor/htm-preact.js"} <= seen
