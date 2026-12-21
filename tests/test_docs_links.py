"""Fast read-only check verifying zero broken internal relative markdown links."""

from __future__ import annotations

from pathlib import Path
import re
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]

_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_LINK_RE = re.compile(r"(?<!\!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_SKIP_SCHEMES = ("http://", "https://", "mailto:", "file://", "tel:", "conversation://")


def _markdown_files() -> list[Path]:
    files: list[Path] = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "benchmarks" / "README.md",
        REPO_ROOT / "alie" / "edge" / "README.md",
        REPO_ROOT / "scripts" / "edge" / "README.md",
        REPO_ROOT / "config" / "opencode_profiles" / "README.md",
    ]
    docs_dir = REPO_ROOT / "docs"
    if docs_dir.is_dir():
        files.extend(sorted(docs_dir.rglob("*.md")))
    return [p for p in files if p.is_file()]


def _extract_links(text: str) -> list[str]:
    stripped = _FENCE_RE.sub("", text)
    stripped = _INLINE_CODE_RE.sub("", stripped)
    return _LINK_RE.findall(stripped)


def test_internal_markdown_links_resolve() -> None:
    broken: list[str] = []
    files = _markdown_files()
    assert files, "Expected at least one markdown file to check"

    for md_path in files:
        content = md_path.read_text(encoding="utf-8", errors="replace")
        rel_src = md_path.relative_to(REPO_ROOT).as_posix()
        for raw_target in _extract_links(content):
            target = raw_target.strip()
            if not target or target.startswith("#") or target.lower().startswith(_SKIP_SCHEMES):
                continue
            path_part = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if not path_part:
                continue
            resolved = (md_path.parent / path_part).resolve()
            if not resolved.exists():
                broken.append(f"{rel_src}: {raw_target} -> {resolved}")

    assert not broken, "Broken internal markdown links found:\n" + "\n".join(broken)
