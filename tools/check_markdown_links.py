"""Проверяет локальные Markdown-ссылки в docs/ и reports/."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)]+)\)")
_EXCEPTIONS_PATH = ROOT / "tools" / "markdown-link-exceptions.txt"


def _load_exceptions() -> set[Path]:
    if not _EXCEPTIONS_PATH.is_file():
        return set()
    return {
        (ROOT / line.strip()).resolve()
        for line in _EXCEPTIONS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }


def check(paths: list[Path]) -> list[tuple[Path, str, Path]]:
    broken: list[tuple[Path, str, Path]] = []
    exceptions = _load_exceptions()
    for path in paths:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for match in LINK_RE.finditer(text):
            raw = match.group(1).strip().strip("<>")
            if not raw or raw.startswith(
                ("#", "http://", "https://", "mailto:", "tel:", "data:")
            ):
                continue
            target = raw.split("#", 1)[0]
            if not target:
                continue
            resolved = (path.parent / target).resolve()
            if not resolved.exists() and resolved not in exceptions:
                broken.append((path, raw, resolved))
    return broken


def main() -> int:
    paths = sorted(
        list((ROOT / "docs").rglob("*.md"))
        + list((ROOT / "reports").rglob("*.md"))
        + [ROOT / "README.md"]
    )
    broken = check(paths)
    for path, raw, resolved in broken:
        print(f"BROKEN {path.relative_to(ROOT)} -> {raw} ({resolved})")
    if broken:
        print(f"Broken links: {len(broken)}", file=sys.stderr)
        return 1
    print(f"Markdown links OK ({len(paths)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
