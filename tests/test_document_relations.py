"""Семейства, AS/FD-связи и TQR-карточки."""

from __future__ import annotations

from pathlib import Path

import pytest
from dds_core.application.document_relation_service import DocumentRelationService
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_card_repository import (
    SqliteDocumentCardRepository,
)
from dds_core.infrastructure.sqlite_document_relation_repository import (
    SqliteDocumentRelationRepository,
)
from dds_core.infrastructure.sqlite_tqr_resolution_repository import (
    SqliteTqrResolutionRepository,
)


@pytest.fixture
def db(tmp_path: Path):
    adapter = SQLiteAdapter(str(tmp_path / "dds.db"))
    DatabaseManager(adapter).ensure_all()
    try:
        yield adapter
    finally:
        adapter.close()


def _service(db: SQLiteAdapter, **kwargs):
    return DocumentRelationService(
        tqr_repository=SqliteTqrResolutionRepository(db),
        card_repository=SqliteDocumentCardRepository(db),
        relation_repository=SqliteDocumentRelationRepository(db),
        **kwargs,
    )


def _add(db: SQLiteAdapter, doc_id: str, path: str, hash_: str) -> None:
    db.execute_write(
        "INSERT INTO documents (doc_id, file_path, file_hash, file_size, "
        "page_count, indexed_at, last_modified) VALUES (?, ?, ?, 10, 1, '', '')",
        (doc_id, path, hash_),
    )


def _page(db: SQLiteAdapter, doc_id: str, text: str) -> None:
    db.execute_write(
        "INSERT INTO page_text (doc_id, page_number, text_content) VALUES (?, 0, ?)",
        (doc_id, text),
    )


def test_card_base_as_fd_tqr(db: SQLiteAdapter) -> None:
    _add(db, "rev0", "TDM/1800-1410-214-DTL-001-0.pdf", "h0")
    _add(db, "rev3", "TDM/1800-1410-214-DTL-001-3.pdf", "h3")
    _add(db, "as", "TDM/1800-1410-214-DTL-001-3-AS001-0.pdf", "ha")
    _add(db, "fd", "TDM/1800-1410-214-DTL-001-3-FD001-0.pdf", "hf")
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-001-C.pdf", "ht")
    _page(
        db,
        "tqr",
        "References\n1800-1410-214-DTL-001-3\nImpact on other WBS objects\n",
    )
    service = _service(db)
    result = service.rebuild()
    assert result["families"] == 2  # base + TQR
    base = service.get_card("rev3")
    assert base is not None
    assert base["role"] == "official"
    assert len(base["family"]["official_revisions"]) == 2
    assert len(base["family"]["as"]) == 1
    assert len(base["family"]["fd"]) == 1
    assert len(base["family"]["tqr"]) == 1

    as_card = service.get_card("as")
    assert as_card is not None
    assert as_card["related"]["base"]["doc_id"] == "rev3"

    tqr_card = service.get_card("tqr")
    assert tqr_card is not None
    assert tqr_card["role"] == "tqr"
    assert tqr_card["related"]["affected_documents"][0]["doc_id"] == "rev3"


def test_rebuild_is_idempotent_and_keeps_unresolved(db: SQLiteAdapter) -> None:
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-001-C.pdf", "ht")
    _page(
        db,
        "tqr",
        "References\n1800-9999-214-DTL-999-0\nImpact\n",
    )
    service = _service(db)
    service.rebuild()
    service.rebuild()
    card = service.get_card("tqr")
    assert card is not None
    assert card["related"]["affected_documents"] == []
    assert len(card["related"]["unresolved"]) == 1


def test_registry_source_is_used_for_tqr(db: SQLiteAdapter) -> None:
    _add(db, "rev0", "TDM/1800-1410-214-DTL-001-0.pdf", "h0")
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-001-C.pdf", "ht")
    db.execute_write(
        "INSERT INTO tqr_registry_entries "
        "(source_file, sheet_name, excel_row, tqr_code, registry_revision, "
        " references_raw, imported_at) VALUES "
        "('r.xlsx','214',2,'1800-1410-214-TQR-001-C',NULL,"
        " '1800-1410-214-DTL-001-0','now')"
    )
    service = _service(db)
    service.rebuild()
    card = service.get_card("tqr")
    assert card is not None
    assert card["related"]["affected_documents"][0]["doc_id"] == "rev0"
    assert card["related"]["affected_documents"][0]["source"] == "registry"


def test_card_api(db: SQLiteAdapter) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from dds_web.api import APIContext, get_context
    from dds_web.api import router as api_router
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    _add(db, "doc", "TDM/1800-1410-214-DTL-001-0.pdf", "h")
    service = _service(db)
    service.rebuild()
    context = APIContext(
        search_engine=None,  # type: ignore[arg-type]
        scan_orchestrator=None,  # type: ignore[arg-type]
        module_lifecycle=None,  # type: ignore[arg-type]
        rd_directory="",
        api_executor=ThreadPoolExecutor(max_workers=1),
        document_relation_service=service,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_context] = lambda: context
    with TestClient(app) as client:
        response = client.get("/api/documents/doc/card")
        assert response.status_code == 200
        payload = response.json()
        assert payload["role"] == "official"
        assert "as" in payload["family"]
        assert "as_" not in payload["family"]
        assert client.get("/api/documents/missing/card").status_code == 404
    context.api_executor.shutdown(wait=True)  # type: ignore[union-attr]


def test_incremental_refresh_picks_up_new_documents(db: SQLiteAdapter) -> None:
    _add(db, "rev0", "TDM/1800-1410-214-DTL-001-0.pdf", "h0")
    service = _service(db)
    service.rebuild()
    assert not service.has_pending_documents()

    _add(db, "rev1", "TDM/1800-1410-214-DTL-001-1.pdf", "h1")
    _add(db, "as", "TDM/1800-1410-214-DTL-001-1-AS001-0.pdf", "ha")
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-002-C.pdf", "ht")
    _page(
        db,
        "tqr",
        "References\n1800-1410-214-DTL-001-1\nImpact\n",
    )
    assert service.has_pending_documents()

    result = service.refresh_incremental()
    assert result["new_documents"] == 3
    assert not service.has_pending_documents()
    assert service.refresh_incremental()["new_documents"] == 0

    card = service.get_card("rev1")
    assert card is not None
    assert len(card["family"]["official_revisions"]) == 2
    assert len(card["family"]["as"]) == 1
    assert len(card["family"]["tqr"]) == 1
    as_card = service.get_card("as")
    assert as_card is not None
    assert as_card["related"]["base"]["doc_id"] == "rev1"


def test_invalid_names_do_not_keep_watcher_pending(db: SQLiteAdapter) -> None:
    _add(db, "bad", "TDM/0000DELETE_me.pdf", "hb")
    service = _service(db)
    assert not service.has_pending_documents()
    assert service.refresh_incremental()["new_documents"] == 0


def test_tqr_resolutions_from_page_text_and_card(db: SQLiteAdapter) -> None:
    _add(db, "rev", "TDM/1800-1410-214-DTL-001-0.pdf", "h0")
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-009-C.pdf", "ht")
    _page(
        db,
        "tqr",
        "References\n1800-1410-214-DTL-001-0\nImpact\n"
        "Customer Resolution/ Решение Заказчика\n"
        "Согласовано с комментариями.\n"
        "AS Resolution/ Решение АН\n"
        "1. Выполнить проверку.\n"
        "Query Classification\n",
    )
    service = _service(db)
    service.rebuild()
    card = service.get_card("tqr")
    assert card is not None
    resolutions = card["resolutions"]
    assert "Согласовано с комментариями" in resolutions["customer_resolution"]
    assert "Выполнить проверку" in resolutions["as_resolution"]
    assert resolutions["source"] == "page_text"


def test_registry_resolution_takes_priority(db: SQLiteAdapter) -> None:
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-010-C.pdf", "ht")
    _page(db, "tqr", "Customer Resolution\nИз PDF")
    db.execute_write(
        "INSERT INTO tqr_registry_entries "
        "(source_file, sheet_name, excel_row, tqr_code, "
        " references_raw, customer_resolution, as_resolution, imported_at) "
        "VALUES ('r','214',10,'1800-1410-214-TQR-010-C','','Из реестра','', 'now')"
    )
    service = _service(db)
    resolution = service.ensure_tqr_resolution("tqr")
    assert resolution["customer_resolution"] == "Из реестра"
    assert resolution["source"] == "registry"


def test_card_api_returns_tqr_resolutions(db: SQLiteAdapter) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from dds_web.api import APIContext, get_context
    from dds_web.api import router as api_router
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-011-C.pdf", "ht")
    _page(
        db,
        "tqr",
        "Customer Resolution/ Решение Заказчика\nСогласовано\n"
        "AS Resolution/ Решение АН\nСогласовано с замечаниями\n",
    )
    service = _service(db)
    service.rebuild()
    context = APIContext(
        search_engine=None,  # type: ignore[arg-type]
        scan_orchestrator=None,  # type: ignore[arg-type]
        module_lifecycle=None,  # type: ignore[arg-type]
        rd_directory="",
        api_executor=ThreadPoolExecutor(max_workers=1),
        document_relation_service=service,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_context] = lambda: context
    with TestClient(app) as client:
        response = client.get("/api/documents/tqr/card")
        assert response.status_code == 200
        data = response.json()
        assert data["resolutions"]["customer_resolution"] == "Согласовано"
        assert "замечаниями" in data["resolutions"]["as_resolution"]
    context.api_executor.shutdown(wait=True)  # type: ignore[union-attr]


def test_registry_refresh_replaces_old_tqr_links(db: SQLiteAdapter) -> None:
    _add(db, "base1", "TDM/1800-1410-214-DTL-001-0.pdf", "h1")
    _add(db, "base2", "TDM/1800-1410-214-DTL-002-0.pdf", "h2")
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-020-C.pdf", "ht")
    db.execute_write(
        "INSERT INTO tqr_registry_entries "
        "(source_file, sheet_name, excel_row, tqr_code, "
        " references_raw, imported_at) VALUES "
        "('r.xlsx','214',20,'1800-1410-214-TQR-020-C',"
        " '1800-1410-214-DTL-001-0','now')"
    )
    service = _service(db)
    service.rebuild()
    assert service.get_card("tqr")["related"]["affected_documents"][0]["doc_id"] == "base1"

    db.execute_write(
        "UPDATE tqr_registry_entries SET references_raw = ? "
        "WHERE tqr_code = '1800-1410-214-TQR-020-C'",
        ("1800-1410-214-DTL-002-0",),
    )
    result = service.refresh_registry_links()
    assert result == {"tqr": 1, "unresolved": 0}
    related = service.get_card("tqr")["related"]["affected_documents"]
    assert [item["doc_id"] for item in related] == ["base2"]


def test_registry_refresh_keeps_manual_relations(db: SQLiteAdapter) -> None:
    _add(db, "base", "TDM/1800-1410-214-DTL-001-0.pdf", "h1")
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-021-C.pdf", "ht")
    service = _service(db)
    service.rebuild()
    db.execute_write(
        "INSERT INTO document_relations "
        "(source_doc_id, target_family_id, target_doc_id, relation_type, "
        " raw_target_code, source, confidence, evidence, review_status, "
        " created_at, updated_at) VALUES (?, NULL, ?, 'tqr_affects', 'MANUAL', "
        " 'manual', 1.0, 'manual', 'confirmed', 'now', 'now')",
        ("tqr", "base"),
    )
    service.refresh_registry_links()
    rows = db.execute(
        "SELECT source, review_status FROM document_relations "
        "WHERE source_doc_id='tqr' AND relation_type='tqr_affects'"
    )
    assert ("manual", "confirmed") in rows


class _FakePdfDocument:
    def __init__(self, words, text=""):
        self.words = words
        self.text = text
        self.closed = False

    def page_count(self) -> int:
        return 1

    def get_page_words(self, _index: int = 0):
        return self.words

    def get_page_text(self, _index: int) -> str:
        return self.text

    def close(self) -> None:
        self.closed = True


class _FakePdfExtractor:
    def __init__(self, document):
        self.document = document

    def open_document(self, _path: str):
        return self.document


def test_tqr_pdf_layout_fallback(db: SQLiteAdapter, tmp_path: Path) -> None:
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-030-C.pdf", "ht")
    words = [
        (10.0, 100.0, 200.0, 110.0, "Customer Resolution/ Решение Заказчика"),
        (210.0, 200.0, 500.0, 210.0, "Согласовано из PDF."),
        (10.0, 300.0, 200.0, 310.0, "AS Resolution/ Решение АН"),
        (210.0, 320.0, 500.0, 330.0, "Ответ АН."),
    ]
    document = _FakePdfDocument(words)
    service = _service(
        db,
        text_extractor=_FakePdfExtractor(document),
        rd_directory=tmp_path,
    )
    result = service.ensure_tqr_resolution("tqr")
    assert result["source"] == "pdf_layout"
    assert "Согласовано" in result["customer_resolution"]
    assert document.closed


def test_tqr_pdf_text_fallback(db: SQLiteAdapter, tmp_path: Path) -> None:
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-031-C.pdf", "ht")
    text = (
        "Customer Resolution/ Решение Заказчика\n"
        "Согласовано из текста.\n"
        "AS Resolution/ Решение АН\n"
        "Ответ из текста.\n"
    )
    document = _FakePdfDocument([], text)
    service = _service(
        db,
        text_extractor=_FakePdfExtractor(document),
        rd_directory=tmp_path,
    )
    result = service.ensure_tqr_resolution("tqr")
    assert result["source"] == "pdf"
    assert "из текста" in result["customer_resolution"]


def test_refresh_registry_without_tqr_is_empty(db: SQLiteAdapter) -> None:
    service = _service(db)
    assert service.refresh_registry_links() == {"tqr": 0, "unresolved": 0}


def test_invalid_document_has_no_family_card(db: SQLiteAdapter) -> None:
    _add(db, "bad", "TDM/0000DELETE_me.pdf", "hb")
    service = _service(db)
    service.rebuild()
    card = service.get_card("bad")
    assert card is not None
    assert card["family"]["family_key"] is None


def test_search_flags_tqr_as_fd(db: SQLiteAdapter) -> None:
    _add(db, "base", "TDM/1800-1410-214-DTL-001-0.pdf", "h0")
    _add(db, "as", "TDM/1800-1410-214-DTL-001-0-AS001-0.pdf", "ha")
    _add(db, "fd", "TDM/1800-1410-214-DTL-001-0-FD001-0.pdf", "hf")
    _add(db, "tqr", "TQR из OT/1800-1410-214-TQR-001-C.pdf", "ht")
    _page(db, "tqr", "References\n1800-1410-214-DTL-001-0\nImpact\n")
    service = _service(db)
    service.rebuild()
    flags = service.get_search_flags(["base", "as", "fd", "tqr"])
    assert flags["base"] == (True, True, False)
    assert flags["as"] == (True, True, False)
    assert flags["fd"] == (True, True, True)
    assert flags["tqr"] == (False, False, False)


def test_rebuild_reports_progress(db: SQLiteAdapter) -> None:
    _add(db, "rev0", "TDM/1800-1410-214-DTL-001-0.pdf", "h0")
    _add(db, "rev1", "TDM/1800-1410-214-DTL-001-1.pdf", "h1")
    service = _service(db)
    calls: list[tuple[int, int]] = []
    service.rebuild(on_progress=lambda processed, total: calls.append((processed, total)))
    assert calls
    assert calls[-1][0] == calls[-1][1]
    assert calls[-1][1] == 2
