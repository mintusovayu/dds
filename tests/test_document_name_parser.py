"""Расширенный разбор имён документов."""

from dds_core.application.file_name_parser import parse_document_name


def test_official_document() -> None:
    parsed = parse_document_name("TDM/1800-1410-214-DTL-001-3.PDF")
    assert parsed.is_valid
    assert parsed.role == "official"
    assert parsed.family_key == "1800-1410-214-DTL-001"
    assert parsed.official_revision == "3"
    assert parsed.document_type_code == "DTL"


def test_as_and_fd_documents() -> None:
    as_doc = parse_document_name("1800-1410-214-DTL-001-3-AS001-1.pdf")
    assert as_doc.role == "as"
    assert as_doc.family_key == "1800-1410-214-DTL-001"
    assert as_doc.construction_number == "001"
    assert as_doc.construction_revision == "1"
    fd_doc = parse_document_name("1800-1410-214-DTL-053-0-FD001-0.pdf")
    assert fd_doc.role == "fd"
    assert fd_doc.construction_kind == "FD"


def test_tqr_is_not_official_or_as() -> None:
    parsed = parse_document_name("1800-1410-215-TQR-003-C.pdf")
    assert parsed.is_valid
    assert parsed.role == "tqr"
    assert parsed.family_key == "1800-1410-215-TQR-003"
    assert parsed.document_type_code == "TQR"
    assert parsed.official_revision == "C"


def test_pas_is_not_as() -> None:
    parsed = parse_document_name("1800-1410-214-PAS-001-0.pdf")
    assert parsed.role == "official"
    assert parsed.family_key == "1800-1410-214-PAS-001"


def test_bad_name() -> None:
    assert not parse_document_name("0000DELETE_me.pdf").is_valid


def test_legacy_parse_file_name_contract() -> None:
    from dds_core.application.file_name_parser import parse_file_name

    parsed = parse_file_name("/data/1800-7350-265-DTL-007-5 - copy.pdf")
    assert parsed.is_valid
    assert parsed.object_code == "7350"
    assert parsed.discipline_code == "265"
    assert parsed.document_type_code == "DTL"
    assert not parse_file_name("bad_name.pdf").is_valid


def test_official_suffix_and_compound() -> None:
    translated = parse_document_name("1800-1412-215-DTL-077-0_TRANSLATION1.pdf")
    assert translated.is_valid
    assert translated.role == "official"
    assert translated.family_key == "1800-1412-215-DTL-077"
    assert translated.official_revision == "0"

    compound = parse_document_name("1800-1100-405-POR-305-820-LYD-001-1.pdf")
    assert compound.is_valid
    assert compound.family_key == "1800-1100-405-POR-305"
    assert compound.is_compound


def test_windows_path_is_normalized_on_posix() -> None:
    from dds_core.application.file_name_parser import parse_file_name

    path = r"TDM\A9PKS300-0000-265-LST-003-X1_Z1.PDF"
    parsed = parse_document_name(path)
    assert parsed.is_valid
    assert parsed.role == "official"
    assert parsed.family_key == "A9PKS300-0000-265-LST-003"
    assert parsed.official_revision == "X1"
    legacy = parse_file_name(path)
    assert legacy.is_valid


def test_a9pk_and_sgc_variants_are_official() -> None:
    a9pk = parse_document_name("A9PK-90-EC216-00331-0.PDF")
    assert a9pk.is_valid
    assert a9pk.role == "official"
    assert a9pk.family_key == "A9PK-90-EC216-00331"
    extended = parse_document_name("A9PK-4-0001-30-1-00001-2.PDF")
    assert extended.is_valid
    assert extended.role == "official"
    sgc = parse_document_name("3610-SGC-19054-01-0.PDF")
    assert sgc.is_valid
    assert sgc.role == "official"


def test_sfl_and_no_revision_are_official() -> None:
    sfl = parse_document_name("3240-SFL-10007-01-0.PDF")
    assert sfl.is_valid
    assert sfl.role == "official"
    assert sfl.family_key == "3240-SFL-10007-01"
    no_rev = parse_document_name("3240-SGC-20008-01.PDF")
    assert no_rev.is_valid
    assert no_rev.role == "official"


def test_a9pk_suffix_is_official() -> None:
    parsed = parse_document_name("A9PK-90-EC216000165-1_B2.PDF")
    assert parsed.is_valid
    assert parsed.role == "official"


def test_other_four_digit_projects_are_official() -> None:
    for name in (
        "3310-STF-10040-01-0.PDF",
        "3420-SCC-10158-01-1.PDF",
        "3510-SMC-10199-01-0.PDF",
    ):
        parsed = parse_document_name(name)
        assert parsed.is_valid, name
        assert parsed.role == "official", name


def test_fd_as_underscore_and_no_official_revision() -> None:
    fd = parse_document_name("1800-1411-215-SPC-001_FD-1.pdf")
    assert fd.is_valid
    assert fd.role == "fd"
    assert fd.family_key == "1800-1411-215-SPC-001"
    assert fd.construction_number is None
    assert fd.construction_revision == "1"

    as_doc = parse_document_name("1800-1411-215-DTL-050-AS-2.pdf")
    assert as_doc.is_valid
    assert as_doc.role == "as"
    assert as_doc.family_key == "1800-1411-215-DTL-050"
    assert as_doc.construction_revision == "2"


def test_fd_hyphen_without_construction_number() -> None:
    fd = parse_document_name("1800-1411-215-DTL-050-FD-1.pdf")
    assert fd.is_valid
    assert fd.role == "fd"
    assert fd.construction_kind == "FD"
    assert fd.construction_revision == "1"
