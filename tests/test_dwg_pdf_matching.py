"""Stage 1: чистый matcher DWG → PDF."""

from __future__ import annotations

import pytest
from dds_core.domain.dwg_pdf_matching import (
    DwgPdfMatch,
    MatchMethod,
    MatchPolicy,
    match_dwg_to_pdf,
    parse_profile,
    summarize_matches,
    validate_matches,
)

BASE = r"TDM\1800-1400-210-PLN-001-0"


@pytest.mark.parametrize(
    ("name", "base", "kind", "lang", "version"),
    [
        (BASE + ".dwg", "18001400210pln0010", "", "", ""),
        (BASE + "_NATIVE.dwg", "18001400210pln0010", "native", "", ""),
        (BASE + "_NATIVE_1.dwg", "18001400210pln0010", "native", "", "1"),
        (BASE + "_NATIVE_v1.dwg", "18001400210pln0010", "native", "", "v1"),
        (BASE + "_NATIVE_EN.dwg", "18001400210pln0010", "native", "en", ""),
        (BASE + "_NATIVE_ENv.DWG", "18001400210pln0010", "native", "env", ""),
        (BASE + "_TRANSLATION.dwg", "18001400210pln0010", "translation", "", ""),
        (BASE + "_TRANSLATION2.dwg", "18001400210pln0010", "translation", "", "2"),
        (BASE + "_TRANSLATION1.pdf", "18001400210pln0010", "translation", "", "1"),
    ],
)
def test_parse_profile_variants(
    name: str, base: str, kind: str, lang: str, version: str
) -> None:
    profile = parse_profile(name)
    assert profile.base_key == base
    assert profile.variant_kind == kind
    assert profile.variant_lang == lang
    assert profile.variant_version == version


def test_profile_preserves_document_revision() -> None:
    profile = parse_profile(r"TDM\A9PK-4-0001-21-1-00002.1-1_NATIVE.dwg")
    assert profile.base_key == "a9pk400012110000211"
    assert profile.variant_kind == "native"


def test_native_and_translation_choose_different_pdf() -> None:
    pdfs = [BASE + ".pdf", BASE + "_TRANSLATION.pdf"]
    dwgs = [BASE + "_NATIVE.dwg", BASE + "_NATIVE_EN.dwg", BASE + "_TRANSLATION2.dwg"]
    matches = match_dwg_to_pdf(dwgs, pdfs)
    by_dwg = {match.dwg_path: match for match in matches}
    assert by_dwg[dwgs[0]].pdf_path == pdfs[0]
    assert by_dwg[dwgs[1]].pdf_path == pdfs[1]
    assert by_dwg[dwgs[2]].pdf_path == pdfs[1]
    assert all(match.method is MatchMethod.VARIANT_EXACT for match in matches)
    assert all(match.confidence == 1.0 for match in matches)


def test_same_parent_is_preferred_for_plain_exact() -> None:
    pdfs = [
        r"TDM\1800-1400-210-PLN-001-0.pdf",
        r"ПД\1800-1400-210-PLN-001-0.pdf",
    ]
    matches = match_dwg_to_pdf(
        [r"TDM\sub\1800-1400-210-PLN-001-0.dwg"], pdfs
    )
    assert matches[0].pdf_path == pdfs[0]
    assert matches[0].method is MatchMethod.EXACT_SAME_TOP
    assert matches[0].candidate_count == 2


def test_same_parent_method() -> None:
    pdfs = [r"TDM\a\1800-1400-210-PLN-001-0.pdf"]
    matches = match_dwg_to_pdf([r"TDM\a\1800-1400-210-PLN-001-0.dwg"], pdfs)
    assert matches[0].method is MatchMethod.EXACT_SAME_PARENT


def test_exact_tie_is_deterministic_and_flagged() -> None:
    pdfs = [
        r"TDM\b\1800-1400-210-PLN-001-0.pdf",
        r"TDM\a\1800-1400-210-PLN-001-0.pdf",
    ]
    matches = match_dwg_to_pdf(
        [r"TDM\1800-1400-210-PLN-001-0.dwg"], pdfs
    )
    assert matches[0].pdf_path == r"TDM\a\1800-1400-210-PLN-001-0.pdf"
    assert matches[0].ambiguous is True
    assert matches[0].confidence == 0.99


def test_similarity_fallback() -> None:
    pdf = r"TDM\1800-1400-210-PLN-001-0-1.pdf"
    match = match_dwg_to_pdf(
        [r"TDM\1800-1400-210-PLN-001-0.dwg"], [pdf]
    )[0]
    assert match.pdf_path == pdf
    assert match.method is MatchMethod.SIMILAR
    assert 0.9 <= match.confidence < 1.0


def test_no_pdf_is_unmatched() -> None:
    match = match_dwg_to_pdf(
        [r"TDM\A9PK-EC003-00002-0.DWG"],
        [r"TDM\1800-1400-210-PLN-001-0.pdf"],
    )[0]
    assert match.pdf_path is None
    assert match.method is MatchMethod.UNMATCHED
    assert match.reason


def test_short_name_is_unmatched() -> None:
    match = match_dwg_to_pdf(["a.dwg"], ["a.pdf"])[0]
    assert match.method is MatchMethod.UNMATCHED
    assert match.pdf_path is None


def test_fuzzy_bucket_cap() -> None:
    pdfs = [
        rf"TDM\1800-1400-210-PLN-{index:03d}-0.pdf"
        for index in range(5)
    ]
    policy = MatchPolicy(max_fuzzy_bucket=1)
    match = match_dwg_to_pdf(
        [r"TDM\1800-1400-210-PLN-999-0.dwg"], pdfs, policy
    )[0]
    assert match.method is MatchMethod.UNMATCHED


def test_one_result_per_dwg_and_permutation_invariance() -> None:
    pdfs = [BASE + ".pdf", BASE + "_TRANSLATION.pdf"]
    dwgs = [BASE + "_NATIVE.dwg", BASE + "_NATIVE_EN.dwg"]
    first = match_dwg_to_pdf(dwgs, pdfs)
    second = match_dwg_to_pdf(dwgs, list(reversed(pdfs)))
    assert [(m.dwg_path, m.pdf_path) for m in first] == [
        (m.dwg_path, m.pdf_path) for m in second
    ]
    assert len(first) == len(dwgs)
    validate_matches(first, dwgs, pdfs)


def test_duplicate_dwg_rejected() -> None:
    with pytest.raises(ValueError, match="Дубликат DWG"):
        match_dwg_to_pdf(["TDM\\a\\1800-1400-210-PLN-001-0.dwg"] * 2, [BASE + ".pdf"])


def test_profile_unicode_and_separators() -> None:
    profile = parse_profile("TDM\\ЁЖ-дом\\1800-1400-210-PLN-001-0_NATIVE_EN.DWG")
    assert profile.base_key == "18001400210pln0010"
    assert profile.variant_lang == "en"


def test_duplicate_pdf_paths_are_deduplicated() -> None:
    pdf = BASE + ".pdf"
    match = match_dwg_to_pdf([BASE + "_NATIVE.dwg"], [pdf, pdf.upper()])[0]
    assert match.pdf_path == pdf
    assert match.candidate_count == 1
    assert match.ambiguous is False


def test_idempotence() -> None:
    pdfs = [BASE + ".pdf", BASE + "_TRANSLATION.pdf"]
    dwgs = [BASE + "_NATIVE.dwg", BASE + "_NATIVE_EN.dwg"]
    first = match_dwg_to_pdf(dwgs, pdfs)
    second = match_dwg_to_pdf(dwgs, pdfs)
    assert [(m.dwg_path, m.pdf_path, m.method) for m in first] == [
        (m.dwg_path, m.pdf_path, m.method) for m in second
    ]


def test_summary() -> None:
    matches = match_dwg_to_pdf(
        [BASE + "_NATIVE.dwg", BASE + "_NATIVE_EN.dwg"],
        [BASE + ".pdf", BASE + "_TRANSLATION.pdf"],
    )
    summary = summarize_matches(matches)
    assert summary.total == 2
    assert summary.matched == 2
    assert summary.unmatched == 0
    assert summary.methods == {"variant_exact": 2}


def test_validate_rejects_unknown_pdf() -> None:
    matches = [DwgPdfMatch("a.dwg", "unknown.pdf", MatchMethod.EXACT_SAME_PARENT, 1.0)]
    with pytest.raises(ValueError, match="PDF отсутствует"):
        validate_matches(matches, ["a.dwg"], ["known.pdf"])
