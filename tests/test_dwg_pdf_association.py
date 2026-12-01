"""Правила DWG → PDF для реестра РД."""

from __future__ import annotations

from tools.dwg_pdf_association import _profile, associate


def test_variant_profile() -> None:
    assert _profile(r"TDM\1800-1400-210-PLN-001-0_NATIVE.dwg")[0:2] == (
        "18001400210pln0010",
        "native",
    )
    assert _profile(r"TDM\1800-1400-210-PLN-001-0_NATIVE_EN.dwg")[0:3] == (
        "18001400210pln0010",
        "native",
        "en",
    )
    assert _profile(r"TDM\1800-1400-210-PLN-001-0_TRANSLATION2.dwg")[0:3] == (
        "18001400210pln0010",
        "translation",
        "",
    )


def test_variant_aware_association() -> None:
    base = r"TDM\1800-1400-210-PLN-001-0"
    pdfs = [base + ".pdf", base + "_TRANSLATION.pdf"]
    dwgs = [
        base + "_NATIVE.dwg",
        base + "_NATIVE_EN.dwg",
        base + "_TRANSLATION2.dwg",
    ]
    rows = associate(dwgs, pdfs)
    by_dwg = {str(row["dwg_path"]): str(row["pdf_path"]) for row in rows}
    assert by_dwg[dwgs[0]] == pdfs[0]
    assert by_dwg[dwgs[1]] == pdfs[1]
    assert by_dwg[dwgs[2]] == pdfs[1]
    assert len(rows) == len(dwgs)


def test_unmatched_is_not_invented() -> None:
    path = r"TDM\A9PK-EC003-00002-0.DWG"
    rows = associate([path], [r"TDM\1800-1400-210-PLN-001-0.pdf"])
    assert rows[0]["pdf_path"] == ""
    assert rows[0]["method"] == "unmatched"
