"""DATA-1: a failure between "write" and "rename" must leave the previous file intact."""
import os

import numpy as np
import pytest

import gtulu as g
from gtulu.config import PresetStore
from gtulu.offline_trainer import _merge_replay_buffer


def _evaluator(bias: float) -> g.ValueNetEvaluator:
    net = g.TinyMLP()
    net.b3 = [bias] * 4
    vn = g.ValueNetEvaluator()
    vn.set_turn_net(3, net)
    return vn


def test_value_net_save_keeps_a_backup_of_the_previous_model(tmp_path):
    path = tmp_path / "value_model.bin"
    assert _evaluator(0.1).save_binary(str(path)) is True
    first = path.read_bytes()

    assert _evaluator(0.2).save_binary(str(path)) is True
    assert (tmp_path / "value_model.bin.bak").read_bytes() == first
    assert path.read_bytes() != first
    assert not (tmp_path / "value_model.bin.tmp").exists()

    reloaded = g.ValueNetEvaluator()
    assert reloaded.load_binary(str(path)) is True and reloaded.has_turn_net(3)


def test_value_net_failed_save_leaves_previous_model_intact(tmp_path):
    path = tmp_path / "value_model.bin"
    assert _evaluator(0.1).save_binary(str(path)) is True
    before = path.read_bytes()

    (tmp_path / "value_model.bin.tmp").mkdir()          # injected fault: the temp file cannot be created
    assert _evaluator(0.2).save_binary(str(path)) is False
    assert path.read_bytes() == before


def test_replay_buffer_merge_survives_a_failed_rename(tmp_path, monkeypatch):
    ckpt = tmp_path / "ckpt_turn1.npz"
    x = np.ones((3, 32), dtype=np.float32)
    y = np.ones((3, 4), dtype=np.float32)
    _merge_replay_buffer(ckpt, x, y)
    before = ckpt.read_bytes()

    def boom(*_a, **_k):
        raise OSError("simulated crash between write and rename")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        _merge_replay_buffer(ckpt, x * 2, y * 2)
    monkeypatch.undo()

    assert ckpt.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ckpt_turn1.npz"]      # no stray temp file


def test_preset_store_survives_a_failed_rename(tmp_path, monkeypatch):
    store = PresetStore(tmp_path / "presets.json")
    store.save_preset({"name": "keep me", "initial_em": 10})
    before = store.list_presets()

    def boom(*_a, **_k):
        raise OSError("simulated crash between write and rename")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        store.save_preset({"name": "new one", "initial_em": 20})
    with pytest.raises(OSError):
        store.delete_preset("keep me")
    monkeypatch.undo()

    assert store.list_presets() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["presets.json"]


def test_atomic_write_retries_transient_sharing_violations(tmp_path, monkeypatch):
    from gtulu.fsutil import atomic_write_text      # Windows: AV / indexers briefly hold new files open

    real_replace = os.replace
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("sharing violation")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    target = tmp_path / "x.json"
    atomic_write_text(target, '{"a": 1}')
    assert target.read_text(encoding="utf-8") == '{"a": 1}'
    assert calls["n"] == 3
