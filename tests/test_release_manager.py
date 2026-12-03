import pytest

from gtulu.release import (
    apply_release,
    load_changelog_ast,
    parse_highlight_lines,
    resolve_next_version,
    find_build_script
)


def test_find_build_script_in_zzz(tmp_path):
    assert find_build_script(tmp_path) is None
    (tmp_path / "zzz").mkdir()
    b = tmp_path / "zzz" / "build.ps1"
    bt = tmp_path / "zzz" / "build_and_test.ps1"
    b.write_text("# build", encoding="utf-8")
    bt.write_text("# build and test", encoding="utf-8")
    assert find_build_script(tmp_path, include_tests=False) == b
    assert find_build_script(tmp_path, include_tests=True) == bt


def test_forward_only_semver_guard():
    assert resolve_next_version("0.2.1", "patch") == "0.2.2"
    assert resolve_next_version("0.2.1", "minor") == "0.3.0"
    assert resolve_next_version("0.2.1", "major") == "1.0.0"
    assert resolve_next_version("0.2.1", "0.2.5") == "0.2.5"

    for bad in ("0.2.1", "0.2.0", "0.1.9", "0.0.1", "abc", "1.2"):
        with pytest.raises(ValueError):
            resolve_next_version("0.2.1", bad)


def test_parse_rich_text_and_nested_bullets():
    items = parse_highlight_lines([
        "**Feature:** Added `ReleaseManager`",
        "-- Supports *nested* sub-bullets",
        "  - And indented dashes with [docs](docs/01_architecture.md)",
        "Plain top-level item",
    ])
    assert len(items) == 2
    assert isinstance(items[0], dict)
    assert items[0]["text"] == "**Feature:** Added `ReleaseManager`"
    assert len(items[0]["sub"]) == 2
    assert items[1] == "Plain top-level item"


def test_release_syncs_only_anchored_app_versions(tmp_path):
    (tmp_path / "python" / "gtulu" / "static").mkdir(parents=True)
    (tmp_path / "cpp" / "src").mkdir(parents=True)

    (tmp_path / "pyproject.toml").write_text(
        'version = "0.2.1"\nrequires = ["pybind11>=2.12"]\n', encoding="utf-8"
    )
    (tmp_path / "CMakeLists.txt").write_text(
        "GIT_TAG v2.13.6\n# should never change pybind11 tag!\n", encoding="utf-8"
    )
    (tmp_path / "cpp" / "src" / "bindings.cpp").write_text(
        'd["version"] = "0.2.1";\n', encoding="utf-8"
    )
    (tmp_path / "python" / "gtulu" / "static" / "index.html").write_text(
        '<span>v0.2.1 • Build ...</span>\n', encoding="utf-8"
    )
    (tmp_path / "python" / "gtulu" / "changelog.py").write_text(
        'from __future__ import annotations\nAPP_VERSION = "0.2.1"\nCHANGELOG = [\n'
        '    {"version": "0.2.1", "date": "2026-12-03", "title": "Init", "highlights": ["Old note"]},\n'
        ']\n',
        encoding="utf-8",
    )

    res = apply_release(
        tmp_path,
        version_spec="patch",
        title="Next Update",
        raw_bullets=["**Fix:** Synced *everything*", "-- Sub detail `ok`"],
        release_date="2026-12-04",
        auto_yes=True,
    )
    assert res["applied"] is True
    assert res["new_version"] == "0.2.2"
    assert 'version = "0.2.2"' in (tmp_path / "pyproject.toml").read_text(encoding="utf-8")
    assert 'd["version"] = "0.2.2";' in (tmp_path / "cpp" / "src" / "bindings.cpp").read_text(encoding="utf-8")
    assert "v0.2.2" in (tmp_path / "python" / "gtulu" / "static" / "index.html").read_text(encoding="utf-8")
    assert "v2.13.6" in (tmp_path / "CMakeLists.txt").read_text(encoding="utf-8")

    cur_v, entries = load_changelog_ast(tmp_path / "python" / "gtulu" / "changelog.py")
    assert cur_v == "0.2.2"
    assert len(entries) == 2
    assert entries[1]["version"] == "0.2.1"  # historical entry preserved!
    assert (tmp_path / "CHANGELOG.md").exists()


def test_release_major_flag(tmp_path):
    (tmp_path / "python" / "gtulu").mkdir(parents=True)
    (tmp_path / "python" / "gtulu" / "changelog.py").write_text(
        'from __future__ import annotations\nAPP_VERSION = "0.2.2"\nCHANGELOG = [\n'
        '    {"version": "0.2.2", "date": "2026-12-03", "title": "Base", "highlights": ["Init"]},\n'
        ']\n',
        encoding="utf-8",
    )
    res = apply_release(
        tmp_path,
        version_spec="patch",
        title="Forced Major",
        raw_bullets=["Big milestone"],
        auto_yes=True,
        is_major=True,
    )
    assert res["applied"] is True
    _, entries = load_changelog_ast(tmp_path / "python" / "gtulu" / "changelog.py")
    assert entries[0].get("major") is True
