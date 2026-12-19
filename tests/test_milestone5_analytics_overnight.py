from datetime import datetime, timedelta
import os
import json
import threading
import urllib.request
import base64

import pytest

from gtulu.config import KnowledgeCache, PresetStore
from gtulu.offline_trainer import parse_deadline, run_overnight_campaign
from gtulu.session import CombatSession
from gtulu.web_ui import create_server
from gtulu.training_manager import TrainingProcessManager


def test_parse_deadline_formats_and_past_rejection():
    future = datetime.now() + timedelta(hours=3)
    s = future.strftime("%d/%m/%Y %H:%M")
    parsed = parse_deadline(s)
    assert parsed.year == future.year and parsed.month == future.month and parsed.day == future.day
    assert parsed.hour == future.hour and parsed.minute == future.minute

    past = (datetime.now() - timedelta(minutes=5)).strftime("%d/%m/%Y %H:%M")
    with pytest.raises(ValueError):
        parse_deadline(past)


def test_overnight_campaign_deadline_and_analytics_population(tmp_path):
    db_path = tmp_path / "overnight.db"
    model_path = tmp_path / "vn.bin"
    until_str = (datetime.now() + timedelta(seconds=25)).strftime("%d/%m/%Y %H:%M:%S")

    rounds = run_overnight_campaign(
        until=until_str,
        games_per_round=6,
        samples_per_turn=8,
        draws_per_state=2,
        opening_hands_per_round=2,
        sim_time_ms=40,
        bell_time_ms=50,
        opening_time_ms=100,
        threads=2,
        priority="below_normal",
        break_every_min=60.0,
        break_duration_min=0.01,
        db_path=db_path,
        model_path=model_path,
        ckpt_dir=tmp_path,
    )
    assert rounds >= 1
    assert model_path.exists()

    cache = KnowledgeCache(db_path)
    summary = cache.get_analytics_summary(model_path)
    assert summary["counts"]["cached_states"] >= 2
    assert summary["counts"]["bellman_samples_total"] >= 8
    assert summary["counts"]["benchmark_games_total"] >= 20

    inv = cache.get_db_inventory(model_path)
    assert inv["cache_rows"] >= 2
    assert cache.clear_opening_cache() >= 2
    assert cache.get_db_inventory(model_path)["cache_rows"] == 0
    cache.vacuum()


def test_web_ui_hub_backgrounds_presets_and_analytics(tmp_path):
    bg_dir = tmp_path / "backgrounds"
    bg_dir.mkdir()
    icons_dir = tmp_path / "icons"
    icons_dir.mkdir()
    presets = PresetStore(tmp_path / "presets.json")
    sess = CombatSession(db_path=tmp_path / "cache.db", model_path=tmp_path / "none.bin")
    srv = create_server("127.0.0.1", 0, session=sess, presets=presets, bg_dir=bg_dir, icons_dir=icons_dir)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        # 1. Monochrome fallback when no PNGs exist
        with urllib.request.urlopen(f"{base}/api/backgrounds") as r:
            bgs = json.loads(r.read().decode())
            assert bgs["files"] == []

        # 2. Drop a dummy PNG and verify serving works
        (bg_dir / "art1.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        with urllib.request.urlopen(f"{base}/api/backgrounds") as r:
            bgs = json.loads(r.read().decode())
            assert bgs["files"] == ["/assets/bg/art1.png"]
        with urllib.request.urlopen(f"{base}/assets/bg/art1.png") as r:
            assert r.status == 200
            assert r.read().startswith(b"\x89PNG")

        # 3. Custom icons serving
        (icons_dir / "antares.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>", encoding="utf-8")
        with urllib.request.urlopen(f"{base}/api/icons") as r:
            ic = json.loads(r.read().decode())
            assert ic["icons"]["antares"] == "/assets/icons/antares.svg"
        with urllib.request.urlopen(f"{base}/assets/icons/antares.svg") as r:
            assert r.status == 200

        # 4. Version, changelog & modular static assets
        with urllib.request.urlopen(f"{base}/api/version") as r:
            ver = json.loads(r.read().decode())
            assert "compile_date" in ver and len(ver["changelog"]) >= 1

        for asset in ("/static/css/app.css",
                      "/static/js/ui.js",
                      "/static/js/api.js",
                      "/static/js/presets.js",
                      "/static/js/app.js",
                      "/static/js/train.js",
                      "/static/js/analyzer.js",
                      "/static/js/changelog.js",
                      "/static/js/db.js",
                      "/static/js/assets.js"):
            with urllib.request.urlopen(f"{base}{asset}") as r:
                assert r.status == 200

        # 5. Quick benchmark & analytics
        req_b = urllib.request.Request(
            f"{base}/api/run_benchmark",
            data=json.dumps({"num_games": 4}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_b) as r:
            assert r.status == 200

        with urllib.request.urlopen(f"{base}/api/analytics") as r:
            ana = json.loads(r.read().decode())
            assert ana["counts"]["benchmark_games_total"] >= 8

        with urllib.request.urlopen(f"{base}/api/db/table?name=benchmark_runs&limit=10") as r:
            tbl = json.loads(r.read().decode())
            assert tbl["table"] == "benchmark_runs" and len(tbl["rows"]) >= 2

        import base64

        # Upload & delete PNG wallpaper via Assets Manager API
        png_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\nTEST").decode("ascii")
        req_up_bg = urllib.request.Request(
            f"{base}/api/assets/bg/upload",
            data=json.dumps({"filename": "uploaded.png", "data_b64": png_b64}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_up_bg) as r:
            assert r.status == 200
        assert (bg_dir / "uploaded.png").is_file()

        req_del_bg = urllib.request.Request(
            f"{base}/api/assets/bg/delete",
            data=json.dumps({"filename": "uploaded.png"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_del_bg) as r:
            assert r.status == 200
        assert not (bg_dir / "uploaded.png").exists()

        # Upload & delete custom icon via Assets Manager API
        svg_b64 = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>").decode("ascii")
        req_up_ic = urllib.request.Request(
            f"{base}/api/assets/icon/upload",
            data=json.dumps({"slot": "rune_herald", "filename": "h.svg", "data_b64": svg_b64}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_up_ic) as r:
            assert r.status == 200
        assert (icons_dir / "rune_herald.svg").is_file()

        req_del_ic = urllib.request.Request(
            f"{base}/api/assets/icon/delete",
            data=json.dumps({"slot": "rune_herald"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_del_ic) as r:
            assert r.status == 200
        assert not (icons_dir / "rune_herald.svg").exists()
    finally:
        srv.shutdown()
        srv.server_close()


def test_training_manager_system_metrics_smoke(tmp_path):
    tm = TrainingProcessManager(tmp_path)
    m1 = tm._sample_system_metrics(os.getpid())
    m2 = tm._sample_system_metrics(os.getpid())
    assert m2["cpu_cores"] >= 1
    if os.name == "nt":
        assert m2["sys_ram_pct"] is not None and 0 <= m2["sys_ram_pct"] <= 100
        assert m2["proc_ram_mb"] is not None and m2["proc_ram_mb"] > 0
