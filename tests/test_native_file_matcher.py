"""Сопоставление PDF и редактируемых копий."""

from __future__ import annotations

from dds_core.application.native_file_matcher import (
    match_native_files,
    normalize_stem,
)


def test_normalizes_native_suffixes() -> None:
    assert normalize_stem("A/1800-1410-214-DTL-001-0_NATIVE.dwg") == normalize_stem(
        "A/1800-1410-214-DTL-001-0.pdf"
    )
    assert normalize_stem("1800-1410-214-DTL-001-0-NATIVE-2.xlsx") == normalize_stem(
        "1800-1410-214-DTL-001-0.pdf"
    )


def test_exact_and_preferred_extension() -> None:
    pdfs = {"dir/1800-1410-214-DTL-001-0.pdf": "d1"}
    result = match_native_files(
        pdfs,
        [
            "dir/1800-1410-214-DTL-001-0_NATIVE.xlsx",
            "dir/1800-1410-214-DTL-001-0_NATIVE.dwg",
        ],
    )
    assert len(result) == 1
    assert result[0].doc_id == "d1"
    assert result[0].extension == ".dwg"


def test_ambiguous_revisions_are_not_guessed() -> None:
    pdfs = {
        "dir/1800-1410-214-DTL-001-0.pdf": "d0",
        "dir/1800-1410-214-DTL-001-1.pdf": "d1",
    }
    result = match_native_files(pdfs, ["dir/1800-1410-214-DTL-001.dwg"])
    assert result == []


def test_similar_name_in_same_directory() -> None:
    pdfs = {"dir/1800-1410-214-DTL-001-0.pdf": "d1"}
    result = match_native_files(pdfs, ["dir/1800-1410-214-DTL-001-0 (copy).dwg"])
    assert len(result) == 1
    assert result[0].doc_id == "d1"
    assert result[0].match_kind == "similar"


def test_unrelated_native_is_ignored() -> None:
    pdfs = {"dir/1800-1410-214-DTL-001-0.pdf": "d1"}
    result = match_native_files(pdfs, ["dir/9999-0000-000-XXX-999-9.dwg"])
    assert result == []


def test_zip_archive_is_editable_package() -> None:
    pdfs = {"dir/1800-1410-214-DTL-001-0.pdf": "d1"}
    result = match_native_files(
        pdfs, ["dir/1800-1410-214-DTL-001-0_NATIVE.zip"]
    )
    assert len(result) == 1
    assert result[0].extension == ".zip"
    assert result[0].match_kind == "exact"


def test_zip_is_preferred_over_office_but_not_over_dwg() -> None:
    pdfs = {"dir/1800-1410-214-DTL-001-0.pdf": "d1"}
    office = match_native_files(
        pdfs,
        [
            "dir/1800-1410-214-DTL-001-0_NATIVE.zip",
            "dir/1800-1410-214-DTL-001-0_NATIVE.xlsx",
        ],
    )
    assert office[0].extension == ".zip"
    cad = match_native_files(
        pdfs,
        [
            "dir/1800-1410-214-DTL-001-0_NATIVE.zip",
            "dir/1800-1410-214-DTL-001-0_NATIVE.dwg",
        ],
    )
    assert cad[0].extension == ".dwg"


def test_zip_archive_suffix_is_normalized() -> None:
    assert normalize_stem("dir/1800-1410-214-DTL-001-0_ARCHIVE.zip") == normalize_stem(
        "dir/1800-1410-214-DTL-001-0.pdf"
    )


def test_zip_does_not_match_similar_codes() -> None:
    pdfs = {"dir/1800-1400-265-TBE-003-0.pdf": "d1"}
    result = match_native_files(
        pdfs, ["dir/1800-1400-265-EDS-003-0.zip"]
    )
    assert result == []
