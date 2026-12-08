"""Role-aware editable matcher tests."""

from __future__ import annotations

from dds_core.application.editable_matcher import match_editable_files


def test_signature_archive_is_not_native() -> None:
    matches = match_editable_files(
        {"TDM/1800-001-265-DTL-001-0.pdf": "doc"}, ["TDM/1800-001-265-DTL-001-0_SIG.zip"]
    )
    assert matches == []


def test_native_archive_is_primary() -> None:
    matches = match_editable_files(
        {"TDM/1800-001-265-DTL-001-0.pdf": "doc"},
        ["TDM/1800-001-265-DTL-001-0_NATIVE.zip", "TDM/1800-001-265-DTL-001-0_SIG.zip"],
    )
    assert len(matches) == 1
    assert matches[0].role == "archive"
    assert matches[0].file_path.endswith("_NATIVE.zip")


def test_translation_variant_matches_translation_pdf() -> None:
    matches = match_editable_files(
        {"TDM/1800-001-265-DTL-001-0_TRANSLATION.pdf": "doc"},
        ["TDM/1800-001-265-DTL-001-0_NATIVE_EN.7z"],
    )
    assert len(matches) == 1
    assert matches[0].role == "archive"
    assert matches[0].variant == "en"


def test_reference_bundle_is_not_primary() -> None:
    matches = match_editable_files(
        {"TDM/1800-001-265-DTL-001-0.pdf": "doc"}, ["TDM/1800-001-265-DTL-001-0_REFERENCE.zip"]
    )
    assert matches == []


def test_similarity_is_not_used_for_ambiguous_identity() -> None:
    matches = match_editable_files(
        {"TDM/1800-001-265-DTL-001-0.pdf": "one", "TDM/A-002.pdf": "two"},
        ["TDM/1800-001-265-DTL-001-0_NATIVE.zip"],
    )
    assert [item.doc_id for item in matches] == ["one"]
