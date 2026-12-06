"""Contract tests for the generated equipment/instrument type dictionary."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DICTIONARY = ROOT / "docs" / "equipment-type-dictionary.json"


def test_dictionary_covers_every_type_group() -> None:
    payload = json.loads(DICTIONARY.read_text(encoding="utf-8"))
    assert payload["total_tags"] == 135_996
    assert payload["total_type_groups"] == 1_708
    assert len(payload["types"]) == 1_708
    keys = {(row["kind"], row["type_code"]) for row in payload["types"]}
    assert len(keys) == 1_708


def test_dri_is_derived_from_bilingual_evidence() -> None:
    payload = json.loads(DICTIONARY.read_text(encoding="utf-8"))
    dri = next(
        row for row in payload["types"]
        if row["kind"] == "equipment" and row["type_code"] == "DRI"
    )
    assert dri["label_ru"] == "Горный электробур"
    assert dri["status"] == "curated"
    assert any("DRI" in tag for tag in dri["samples"])


def test_unreviewed_groups_do_not_get_invented_labels() -> None:
    payload = json.loads(DICTIONARY.read_text(encoding="utf-8"))
    assert payload["needs_review_groups"] > 0
    for row in payload["types"]:
        if row["status"] == "needs_review":
            assert row["label_ru"] == ""
