"""Tests for DWG audit determinism/scene agreement helpers."""

from __future__ import annotations

from tools.dwg_corpus_verify import fingerprint, scene_agreement


def _audit() -> dict:
    return {
        "audit_version": 1,
        "scene_format_version": 3,
        "extractor_version": 42,
        "file_sha256": "a" * 64,
        "acad_version": "AC1032",
        "entities": 1,
        "layouts": [{"name": "Model", "kind": "model", "entities": 1, "unsupported": 0, "invalid_bbox": 0}],
        "kinds": {"LINE": 1},
        "unsupported_kinds": {},
        "invalid_bbox": 0,
        "duplicate_handles": 0,
        "extents": [0, 0, 0, 1, 1, 0],
        "extents_valid": True,
        "spaces": {"model": 1},
    }


def _scene() -> dict:
    return {
        "file_sha256": "a" * 64,
        "layouts": [{"name": "Model", "kind": "model"}],
        "entities": [{"kind": "LINE", "space": "model"}],
        "extents": [0, 0, 0, 1, 1, 0],
    }


def test_fingerprint_ignores_duration() -> None:
    first = _audit()
    second = {**_audit(), "duration_ms": 999}
    assert fingerprint(first) == fingerprint(second)


def test_fingerprint_detects_kind_change() -> None:
    changed = _audit()
    changed["kinds"] = {"LINE": 1, "TEXT": 1}
    assert fingerprint(_audit()) != fingerprint(changed)


def test_scene_agreement_accepts_matching_scene() -> None:
    assert scene_agreement(_audit(), _scene()) == []


def test_scene_agreement_reports_count_and_layout() -> None:
    scene = _scene()
    scene["entities"] = []
    scene["layouts"] = [{"name": "Other", "kind": "paper"}]
    errors = scene_agreement(_audit(), scene)
    assert any("entity count" in error for error in errors)
    assert any("layouts differ" in error for error in errors)
