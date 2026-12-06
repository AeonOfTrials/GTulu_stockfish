"""DOC-1: documentation / licence links must resolve - with the exact case, because GitHub and Linux are case-sensitive."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def exists_exact(rel: str) -> bool:
    """Case-sensitive existence check that also fails on Windows/macOS, where a wrong case 'works' locally."""
    here = ROOT
    for part in Path(rel).parts:
        if part not in {child.name for child in here.iterdir()}:
            return False
        here = here / part
    return True


def test_readme_relative_links_resolve():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    targets = [t for t in re.findall(r"\]\(([^)\s#]+)\)", text) if not re.match(r"^[a-z][a-z0-9+.-]*:", t)]
    assert targets, "README should link to its docs"
    assert [t for t in targets if not exists_exact(t)] == []


def test_doc_viewer_paths_resolve():
    js = (ROOT / "python/gtulu/static/js/api.js").read_text(encoding="utf-8")
    doc_paths = set(re.findall(r"['\"](docs/[\w./-]+\.md)['\"]", js))
    assert doc_paths, "api.js should know at least the architecture doc"
    assert [p for p in sorted(doc_paths) if not exists_exact(p)] == []

    web_ui = (ROOT / "python/gtulu/web_ui.py").read_text(encoding="utf-8")
    allowed = re.findall(r'^\s+"([\w./-]+)": \(ROOT_DIR', web_ui, re.M)
    assert {"README.md", "LICENSE"} <= set(allowed)
    assert [p for p in allowed if not exists_exact(p)] == []


def test_licence_is_the_full_apache_text_with_a_notice():
    lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
    for must_have in ("TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION",
                      "institute patent litigation",          # section 3 termination sentence (dropped by abridged copies)
                      "END OF TERMS AND CONDITIONS",
                      "APPENDIX: How to apply the Apache License"):
        assert must_have in lic
    assert not exists_exact("LICENCE")                        # one spelling only

    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "Copyright 2026 Yumi / AeonOfTrials" in notice and "[" not in notice
