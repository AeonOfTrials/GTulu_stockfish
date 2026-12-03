from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from gtulu.config import ROOT_DIR

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
SKIP_DIRS = {".venv", "venv", "build", "dist", ".git", "__pycache__", ".pytest_cache", "data", "assets", "tests",
             ".idea", ".vscode"}
SCAN_EXTS = {".toml", ".py", ".cpp", ".hpp", ".h", ".html", ".js", ".md"}


def parse_semver(ver: str) -> tuple[int, int, int]:
    m = SEMVER_RE.match(ver.strip())
    if not m:
        raise ValueError(f"Invalid semantic version '{ver}'. Expected 'MAJOR.MINOR.PATCH' (e.g. '0.2.2').")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def resolve_next_version(current_ver: str, spec: str) -> str:
    cur = parse_semver(current_ver)
    s = spec.strip().lower()
    if s == "patch":
        return f"{cur[0]}.{cur[1]}.{cur[2] + 1}"
    if s == "minor":
        return f"{cur[0]}.{cur[1] + 1}.0"
    if s == "major":
        return f"{cur[0] + 1}.0.0"

    nxt = parse_semver(spec)
    if nxt <= cur:
        raise ValueError(
            f"Version must strictly move forward! Requested '{spec}' <= current '{current_ver}'."
        )
    return f"{nxt[0]}.{nxt[1]}.{nxt[2]}"


def load_changelog_ast(changelog_py: Path) -> tuple[str, list[dict]]:
    src = changelog_py.read_text(encoding="utf-8")
    tree = ast.parse(src)
    app_ver = None
    entries = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "APP_VERSION":
                    app_ver = ast.literal_eval(node.value)
                elif isinstance(tgt, ast.Name) and tgt.id == "CHANGELOG":
                    entries = ast.literal_eval(node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "CHANGELOG":
            if node.value is not None:
                entries = ast.literal_eval(node.value)
    if not isinstance(entries, list) or not entries:
        raise RuntimeError(f"Could not parse CHANGELOG list from {changelog_py}")
    top_ver = str(entries[0]["version"])
    if app_ver and parse_semver(app_ver) > parse_semver(top_ver):
        return app_ver, entries
    return top_ver, entries


def parse_highlight_lines(raw_lines: list[str]) -> list[str | dict]:
    items: list[str | dict] = []
    for raw in raw_lines:
        stripped = raw.rstrip()
        if not stripped.strip():
            continue
        is_sub = stripped.startswith("  -") or stripped.startswith("\t-") or stripped.lstrip().startswith("-- ")
        if is_sub:
            clean = stripped.lstrip()
            if clean.startswith("-- "):
                clean = clean[3:].strip()
            elif clean.startswith("- "):
                clean = clean[2:].strip()
            if not items:
                items.append(clean)
            elif isinstance(items[-1], str):
                items[-1] = {"text": items[-1], "sub": [clean]}
            else:
                items[-1]["sub"].append(clean)
        else:
            clean = stripped.strip()
            if clean.startswith("- "):
                clean = clean[2:].strip()
            items.append(clean)
    return items


def format_changelog_py(app_ver: str, entries: list[dict]) -> str:
    lines = [
        "from __future__ import annotations",
        "",
        f'APP_VERSION = "{app_ver}"',
        "",
        "CHANGELOG: list[dict] = [",
    ]
    for entry in entries:
        lines.append("    {")
        lines.append(f'        "version": {entry["version"]!r},')
        lines.append(f'        "date": {entry["date"]!r},')
        lines.append(f'        "title": {entry["title"]!r},')
        if entry.get("major"):
            lines.append('        "major": True,')
        lines.append('        "highlights": [')
        for h in entry["highlights"]:
            if isinstance(h, str):
                lines.append(f"            {h!r},")
            else:
                lines.append("            {")
                lines.append(f'                "text": {h["text"]!r},')
                lines.append('                "sub": [')
                for s in h.get("sub", []):
                    lines.append(f"                    {s!r},")
                lines.append("                ],")
                lines.append("            },")
        lines.append("        ],")
        lines.append("    },")
    lines.append("]")
    lines.append("")
    return "\n".join(lines)


def format_changelog_md(entries: list[dict]) -> str:
    lines = ["# Changelog", ""]
    for entry in entries:
        badge = " ★ MAJOR" if entry.get("major") else ""
        lines.append(f'## v{entry["version"]}{badge} — {entry["title"]} ({entry["date"]})')
        lines.append("")
        for h in entry["highlights"]:
            if isinstance(h, str):
                lines.append(f"- {h}")
            else:
                lines.append(f'- {h["text"]}')
                for s in h.get("sub", []):
                    lines.append(f"  - {s}")
        lines.append("")
    return "\n".join(lines)


def _anchored_version_patterns() -> list[re.Pattern[str]]:
    sv = r"\d+\.\d+\.\d+"
    return [
        re.compile(rf'(^version\s*=\s*["\']){sv}(["\'])'),
        re.compile(rf'(APP_VERSION\s*=\s*["\']){sv}(["\'])'),
        re.compile(rf'(["\']version["\']\s*[:=]\s*["\']){sv}(["\'])'),
        re.compile(rf'(\bd\["version"\]\s*=\s*["\']){sv}(["\'])'),
        re.compile(rf'(\bv){sv}(\s*•\s*Build)'),
    ]


def scan_version_sync_targets(root_dir: Path, old_ver: str, new_ver: str) -> list[dict]:
    patterns = _anchored_version_patterns()
    skip_files = {"changelog.py", "CHANGELOG.md", "ICONS.md"}
    changes: list[dict] = []

    for path in sorted(root_dir.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in path.relative_to(root_dir).parts):
            continue
        if path.name in skip_files or path.suffix.lower() not in SCAN_EXTS:
            continue

        try:
            orig = path.read_text(encoding="utf-8")
        except Exception:
            continue

        lines = orig.splitlines(keepends=True)
        line_diffs = []
        new_lines = []
        changed = False
        for idx, line in enumerate(lines, 1):
            updated = line
            for pat in patterns:
                updated = pat.sub(rf"\g<1>{new_ver}\g<2>", updated)
            if updated != line:
                changed = True
                line_diffs.append((idx, line.strip(), updated.strip()))
            new_lines.append(updated)

        if changed:
            changes.append({
                "path": path,
                "rel": str(path.relative_to(root_dir)),
                "diffs": line_diffs,
                "new_content": "".join(new_lines),
                "is_cpp": path.suffix.lower() in {".cpp", ".hpp", ".h"},
            })
    return changes


def find_build_script(root_dir: Path, include_tests: bool = False) -> Path | None:
    candidates = (
        [
            root_dir / "zzz" / "build_and_test.ps1",
            root_dir / "build_and_test.ps1",
            root_dir / "zzz" / "build.ps1",
            root_dir / "build.ps1",
        ]
        if include_tests
        else [
            root_dir / "zzz" / "build.ps1",
            root_dir / "build.ps1",
        ]
    )
    for p in candidates:
        if p.is_file():
            return p
    return None


def apply_release(
        root_dir: Path,
        version_spec: str,
        title: str,
        raw_bullets: list[str],
        release_date: str | None = None,
        dry_run: bool = False,
        auto_yes: bool = False,
        run_build: bool = False,
        run_tests: bool = False,
        is_major: bool = False,
) -> dict:
    changelog_py = root_dir / "python" / "gtulu" / "changelog.py"
    changelog_md = root_dir / "CHANGELOG.md"

    cur_ver, entries = load_changelog_ast(changelog_py)
    new_ver = resolve_next_version(cur_ver, version_spec)
    if any(str(e["version"]) == new_ver for e in entries):
        raise ValueError(f"Version {new_ver} already exists in CHANGELOG.")

    highlights = parse_highlight_lines(raw_bullets)
    if not highlights:
        raise ValueError("At least one changelog bullet is required.")

    new_entry: dict = {
        "version": new_ver,
        "date": release_date or date.today().isoformat(),
        "title": title.strip(),
        "highlights": highlights,
    }
    if is_major or (parse_semver(new_ver)[0] > parse_semver(cur_ver)[0]):
        new_entry["major"] = True

    updated_entries = [new_entry] + entries
    sync_targets = scan_version_sync_targets(root_dir, cur_ver, new_ver)

    print(f"\n=== Release Preview: v{cur_ver} -> v{new_ver}{' [MAJOR]' if new_entry.get('major') else ''} ===")
    print(f"Title: {new_entry['title']} ({new_entry['date']})")
    for h in highlights:
        if isinstance(h, str):
            print(f"  • {h}")
        else:
            print(f"  • {h['text']}")
            for s in h.get("sub", []):
                print(f"      ◦ {s}")

    print("\nFiles to update:")
    print(f"  - {changelog_py.relative_to(root_dir)} (prepend v{new_ver})")
    print("  - CHANGELOG.md (sync GitHub Markdown changelog)")
    for t in sync_targets:
        print(f"  - {t['rel']}")
        for ln, before, after in t["diffs"]:
            print(f"      L{ln}: {before}  -->  {after}")

    if dry_run:
        print("\n[Dry-Run] No files written.")
        return {"old_version": cur_ver, "new_version": new_ver, "synced_files": [t["rel"] for t in sync_targets],
                "applied": False}

    if not auto_yes:
        ans = input(f"\nApply release v{new_ver} and sync {len(sync_targets)} file(s)? [y/N]: ").strip().lower()
        if ans not in ("y", "yes"):
            print("Aborted — nothing modified.")
            return {"old_version": cur_ver, "new_version": new_ver, "synced_files": [], "applied": False}

    changelog_py.write_text(format_changelog_py(new_ver, updated_entries), encoding="utf-8")
    changelog_md.write_text(format_changelog_md(updated_entries), encoding="utf-8")
    cpp_touched = False
    for t in sync_targets:
        t["path"].write_text(t["new_content"], encoding="utf-8")
        if t["is_cpp"]:
            cpp_touched = True

    print(f"\n[Done] Released v{new_ver}!")
    script = find_build_script(root_dir, include_tests=run_tests)
    if cpp_touched:
        if run_build:
            if script is not None:
                rel_s = script.relative_to(root_dir)
                print(f"[Build] Running {rel_s}...")
                subprocess.run(
                    ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                    cwd=str(root_dir),
                    check=True,
                )
            else:
                print("[Build] No build.ps1 found — falling back to pip editable build...")
                subprocess.run(
                    [sys.executable, "-m", "pip", "install", "-e", ".", "--no-build-isolation", "--force-reinstall",
                     "--no-deps"],
                    cwd=str(root_dir),
                    check=True,
                )
                if run_tests:
                    subprocess.run([sys.executable, "-m", "pytest", "-v"], cwd=str(root_dir), check=True)
        else:
            hint = f".\\{script.relative_to(root_dir)}" if script else "pip install -e . --no-build-isolation"
            print(
                f"[Note] C++ version macro updated — run '{hint}' to embed the new compile date & version into gtulu_cpp.pyd.")
    elif run_tests:
        subprocess.run([sys.executable, "-m", "pytest", "-v"], cwd=str(root_dir), check=True)

    return {"old_version": cur_ver, "new_version": new_ver, "synced_files": [t["rel"] for t in sync_targets],
            "applied": True}


def main() -> None:
    parser = argparse.ArgumentParser(description="GTulu Change Logger & Codebase Version Sync")
    parser.add_argument("version", nargs="?", help="New version (e.g. '0.2.2', 'patch', 'minor', 'major')")
    parser.add_argument("-t", "--title", type=str, help="Release title")
    parser.add_argument("-m", "--message", action="append", dest="messages",
                        help="Changelog bullet (repeatable; prefix '-- ' for sub-bullet)")
    parser.add_argument("--major", action="store_true", help="Force Major Flag & large Z-axis shift on roadmap")
    parser.add_argument("--dry-run", action="store_true", help="Preview version bumps without writing files")
    parser.add_argument("-y", "--yes", action="store_true", help="Apply without confirmation prompt")
    parser.add_argument("--build", action="store_true", help="Run zzz/build.ps1 (or build.ps1) if C++ files changed")
    parser.add_argument("--test", action="store_true", help="Also run tests (uses zzz/build_and_test.ps1 with --build)")
    args = parser.parse_args()

    changelog_py = ROOT_DIR / "python" / "gtulu" / "changelog.py"
    cur_ver, _ = load_changelog_ast(changelog_py)

    if args.version and args.title and args.messages:
        apply_release(
            ROOT_DIR,
            args.version,
            args.title,
            args.messages,
            dry_run=args.dry_run,
            auto_yes=args.yes,
            run_build=args.build,
            run_tests=args.test,
            is_major=args.major,
        )
        return

    print(f"GTulu Change Logger | Current version: v{cur_ver}")
    v_spec = args.version or input("New version (e.g. 0.2.2 or 'patch'/'minor'/'major'): ").strip()
    resolved = resolve_next_version(cur_ver, v_spec)
    print(f" -> Forward bump validated: v{cur_ver} -> v{resolved}")

    title = args.title or input("Release title: ").strip()
    is_major = args.major
    if not is_major and parse_semver(resolved)[0] == parse_semver(cur_ver)[0]:
        ans_m = input("Mark as Major Milestone (flag + large Z-axis shift)? [y/N]: ").strip().lower()
        is_major = ans_m in ("y", "yes")

    print("Enter pointed bullets (empty line to finish).")
    print("  Rich text: **bold**, *italic*, `code`, [label](docs/...). Start with '-- ' for a sub-bullet.")
    bullets: list[str] = list(args.messages or [])
    if not bullets:
        while True:
            line = input("  > ")
            if not line.strip():
                break
            bullets.append(line)

    apply_release(
        ROOT_DIR,
        resolved,
        title,
        bullets,
        dry_run=args.dry_run,
        auto_yes=args.yes,
        run_build=args.build,
        run_tests=args.test,
        is_major=is_major,
    )


if __name__ == "__main__":
    main()
