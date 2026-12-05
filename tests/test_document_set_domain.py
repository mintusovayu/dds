"""Доменные правила состава комплекта."""

from __future__ import annotations

from dds_core.domain.document_set import latest_members, pdf_members


def _row(key, doc, role, rev, kind="", number="", path=None):
    return (key, doc, role, rev, kind, number, path or f"{key}.pdf", 1, 1)


def test_latest_members_keeps_role_and_construction_variants() -> None:
    rows = [
        _row("1800-2810-270-DTL-001", "old", "official", "0"),
        _row("1800-2810-270-DTL-001", "new", "official", "C"),
        _row("1800-2810-270-DTL-001", "as1", "as", "C", "AS", "001"),
        _row("1800-2810-270-DTL-001", "as2", "as", "C", "AS", "002"),
        _row("1800-2810-270-TQR-001", "tqr", "tqr", "C"),
    ]
    members = latest_members(rows)
    by_id = {m.doc_id: m for m in members}
    assert set(by_id) == {"new", "as1", "as2", "tqr"}
    assert by_id["new"].revision == "C"
    assert by_id["as2"].construction_number == "002"


def test_pdf_members_filters_and_orders_roles() -> None:
    rows = [
        _row("1800-2810-270-DTL-001", "tqr", "tqr", "C"),
        _row("1800-2810-270-DTL-001", "fd", "fd", "C"),
        _row("1800-2810-270-DTL-001", "official", "official", "C"),
        _row("1800-2810-270-DTL-001", "as", "as", "C", "AS", "002"),
        _row("1800-2810-270-DTL-001", "as1", "as", "C", "AS", "001"),
    ]
    selected = pdf_members(latest_members(rows))
    assert [item.doc_id for item in selected] == ["official", "as1", "as", "fd"]
