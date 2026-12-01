"""Стандартная часть имени файла."""

from dds_core.application.file_name_parser import parse_document_name


def test_standard_part_of_construction_sheet() -> None:
    parsed = parse_document_name("1800-1410-214-DTL-001-3-AS001-0-очень_важный_документ.pdf")
    assert parsed.standard_name == "1800-1410-214-DTL-001-3-AS001-0"
    assert parsed.file_name.endswith("очень_важный_документ")


def test_standard_part_of_plain_and_tqr() -> None:
    assert (
        parse_document_name("1800-1410-214-DTL-001-3.pdf").standard_name
        == "1800-1410-214-DTL-001-3"
    )
    assert (
        parse_document_name("1800-1410-214-TQR-001-C.pdf").standard_name
        == "1800-1410-214-TQR-001-C"
    )


def test_unknown_name_keeps_full_stem() -> None:
    assert parse_document_name("very important document.pdf").standard_name == (
        "very important document"
    )
