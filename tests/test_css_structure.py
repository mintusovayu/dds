"""Структурные проверки base.css."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

import pytest

CSS_DIR = Path(__file__).resolve().parents[1] / "dds_web" / "static" / "css"
CSS_FILES = [CSS_DIR / "base.css", CSS_DIR / "responsive.css"]


def _rules(text: str):
    """Возвращает (context, selector, body) без комментариев."""
    result = []

    def parse(chunk: str, context: str = "") -> None:
        i = 0
        while i < len(chunk):
            while i < len(chunk) and chunk[i].isspace():
                i += 1
            if chunk.startswith("/*", i):
                end = chunk.find("*/", i + 2)
                i = len(chunk) if end < 0 else end + 2
                continue
            open_brace = chunk.find("{", i)
            if open_brace < 0:
                return
            selector = chunk[i:open_brace].strip()
            depth = 1
            j = open_brace + 1
            while j < len(chunk) and depth:
                if chunk[j] == "{":
                    depth += 1
                elif chunk[j] == "}":
                    depth -= 1
                j += 1
            body = chunk[open_brace + 1 : j - 1]
            if selector.startswith("@media"):
                parse(body, context + "|" + selector)
            elif selector and not selector.startswith("@"):
                result.append((context, selector, body))
            i = j

    parse(text)
    return result


@pytest.mark.parametrize("path", CSS_FILES, ids=lambda p: p.name)
def test_braces_are_balanced(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count("{") == text.count("}")


@pytest.mark.parametrize("path", CSS_FILES, ids=lambda p: p.name)
def test_no_exact_duplicate_rules(path: Path) -> None:
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for context, selector, body in _rules(path.read_text(encoding="utf-8")):
        groups[(context, selector)].append(re.sub(r"\s+", " ", body.strip()))
    duplicates = [
        key for key, bodies in groups.items() if len(bodies) > 1 and len(set(bodies)) == 1
    ]
    assert not duplicates, duplicates


def test_hidden_status_items_have_css_guard() -> None:
    text = (CSS_DIR / "base.css").read_text(encoding="utf-8")
    assert ".status-bar__item[hidden]" in text
    assert "display: none !important" in text


def test_responsive_layer_is_not_duplicated_in_base() -> None:
    base = (CSS_DIR / "base.css").read_text(encoding="utf-8")
    responsive = (CSS_DIR / "responsive.css").read_text(encoding="utf-8")
    assert "Mobile layout" not in base
    assert "Mobile layout" in responsive
