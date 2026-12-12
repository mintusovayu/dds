"""Context strategy: packs must stay bounded and meta-only."""

from __future__ import annotations

import ast
from pathlib import Path

from tools.agent_context import build, render

ROOT = Path(__file__).resolve().parents[1]


def test_representative_packs_are_bounded() -> None:
    for aspect_id in ("web_ui_shell", "test_quality", "context_strategy"):
        text = render(build(aspect_id))
        assert len(text) <= 20_000, (aspect_id, len(text))
        assert "## Aspect files" in text
        assert "## Agent rules" in text


def test_context_strategy_has_no_runtime_imports() -> None:
    tree = ast.parse((ROOT / "tools" / "agent_context.py").read_text(encoding="utf-8"))
    imports = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    }
    assert all(not mod.startswith(("dds_core", "dds_web")) for mod in imports)


def test_context_pack_is_progressive_not_source_dump() -> None:
    text = render(build("test_quality"))
    assert "def test_" not in text
    assert "class " not in text
