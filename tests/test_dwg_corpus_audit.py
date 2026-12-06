"""Tests for the non-visual DWG corpus audit aggregator."""

from __future__ import annotations

import json
from pathlib import Path

from tools.dwg_corpus_audit import AuditItem, _load_seen, _manifest_items, _stratified, _summarise


def test_manifest_items_filter_and_sizes(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            [
                {"path": "A/one.dwg", "size": 10},
                {"path": "A/readme.txt", "size": 1},
                {"path": "B/two.DWG", "size": 20},
            ]
        ),
        encoding="utf-8",
    )
    items = _manifest_items(manifest, tmp_path / "src")
    assert [item.relative_path for item in items] == ["A/one.dwg", "B/two.DWG"]
    assert items[0].expected_size == 10
    assert items[1].path == tmp_path / "src" / "B/two.DWG"


def test_summary_keeps_failures_and_counts() -> None:
    summary = _summarise(
        [
            {
                "ok": True,
                "entities": 10,
                "unsupported": 2,
                "invalid_bbox": 1,
                "duplicate_handles": 0,
                "text_chars": 7,
                "extents_valid": True,
                "layouts_count": 2,
                "kinds": {"LINE": 8, "TEXT": 2},
                "unsupported_kinds": {"PROXY_TEXT": 2},
                "stats": {"xref_external": 2, "xref_missing": 1, "xref_records": 2},
            },
            {"ok": False, "error": "RuntimeError: bad file"},
        ]
    )
    assert summary["files_total"] == 2
    assert summary["files_ok"] == 1
    assert summary["files_failed"] == 1
    assert summary["entities"] == 10
    assert summary["unsupported_kinds"] == {"PROXY_TEXT": 2}
    assert summary["xref_external"] == 2
    assert summary["xref_missing"] == 1
    assert summary["errors"] == {"RuntimeError: bad file": 1}


def test_load_seen_skips_invalid_lines(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    path.write_text(
        '{"path": "A/one.dwg"}\nnot-json\n{"path": "B/two.dwg"}\n',
        encoding="utf-8",
    )
    assert _load_seen(path) == {"A/one.dwg", "B/two.dwg"}


def test_stratified_sample_covers_all_top_folders() -> None:
    items = [AuditItem(f"{top}/{index}.dwg", Path(f"/{top}/{index}.dwg")) for top in ("A", "B", "C") for index in range(5)]
    selected = _stratified(items, 6, seed=7)
    assert len(selected) == 6
    assert {item.relative_path.split("/", 1)[0] for item in selected} == {"A", "B", "C"}
