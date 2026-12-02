"""Tag cards: extraction, normalization and evidence."""

from __future__ import annotations

from dds_core.application.tag_lookup_service import TagLookupService
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_tag_repository import SqliteTagRepository


def test_tag_repository_builds_ind_card(tmp_path) -> None:
    db = SQLiteAdapter(str(tmp_path / "tags.db"))
    DatabaseManager(db).ensure_all()
    try:
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, document_type_code, "
            "doc_title, object_code) VALUES (?, ?, ?, ?, ?, ?)",
            ("ind1", r"TDM\IND-001.pdf", "h1", "IND", "INSTRUMENT INDEX - MINE UTILITIES", "1500"),
        )
        text = "\n".join(
            [
                "Instrument Index",
                "0",
                "1550-XV-0008",
                "Mill Operations Fire Water Tank No.1 Raw Water Inlet",
                "XV - Butterfly On/Off Valve - Motorized",
                "1500-225-PID-145",
                "---",
                "1550-X-0008",
                "A9PKS300-1500-270-LYD-002",
                "---",
                "---",
                "1550-TNK-0001",
                "HART_AI",
                "1510-RIO-0002",
                "1510-WFR-11740-C1AL-100-ET",
                "---",
                "---",
                "---",
                "---",
                "1550 - Fire Water",
            ]
        )
        db.execute_write(
            "INSERT INTO page_text (doc_id, page_number, text_content) "
            "VALUES ('ind1', 50, ?)",
            (text,),
        )
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, document_type_code, "
            "doc_title) VALUES (?, ?, ?, ?, ?)",
            (
                "drawing1",
                r"TDM\3710-AHU-0001-SCM.pdf",
                "h2",
                "SCM",
                "3710-AHU-0001 SCHEMATIC AND WIRING DIAGRAM",
            ),
        )
        repo = SqliteTagRepository(db)
        assert repo.rebuild() >= 2
        card = TagLookupService(repo).get("1550-xv-0008")
        assert card is not None
        assert card.kind == "instrument"
        assert card.service == "Mill Operations Fire Water Tank No.1 Raw Water Inlet"
        assert card.instrument_type == "Butterfly On/Off Valve - Motorized"
        assert card.panel == "1510-RIO-0002"
        assert card.equipment == "1550-TNK-0001"
        assert card.io_type == "HART_AI"
        assert card.location_drawing == "A9PKS300-1500-270-LYD-002"
        assert card.wbs == "1550"
        assert any(item.field == "pid" for item in card.evidence)
        assert TagLookupService(repo).get("3710-AHU-0001") is not None
        assert TagLookupService(repo).get("no-such-tag") is None
    finally:
        db.close()


def test_tag_card_api(tmp_path) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    from dds_web.api import router as api_router
    from dds_web.context import get_search_deps
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    db = SQLiteAdapter(str(tmp_path / "api.db"))
    DatabaseManager(db).ensure_all()
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, doc_title) "
            "VALUES ('d1', 'A.pdf', 'h1', '3710-AHU-0001 SCHEMATIC')"
        )
        repo = SqliteTagRepository(db)
        repo.rebuild()
        service = TagLookupService(repo)
        deps = SimpleNamespace(
            tag_lookup_service=service,
            api_executor=executor,
            search_engine=None,
            search_suggestion_service=None,
            document_relation_service=None,
            native_file_repository=None,
            event_bus=SimpleNamespace(publish=lambda _event: None),
            enrichment_cache=None,
        )
        app = FastAPI()
        app.include_router(api_router)
        app.dependency_overrides[get_search_deps] = lambda: deps
        with TestClient(app) as client:
            response = client.get("/api/tags/3710-AHU-0001")
            assert response.status_code == 200
            assert response.json()["tag"] == "3710-AHU-0001"
            search = client.get("/api/tags/search", params={"q": "3710"})
            assert search.status_code == 200
            assert search.json()["total"] >= 1
            assert search.json()["items"][0]["tag"] == "3710-AHU-0001"
            missing = client.get("/api/tags/9999-XXX-9999")
            assert missing.status_code == 404
    finally:
        executor.shutdown(wait=True)
        db.close()


def test_tag_repository_resolves_datasheet_local_alias(tmp_path) -> None:
    db = SQLiteAdapter(str(tmp_path / "alias.db"))
    DatabaseManager(db).ensure_all()
    try:
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, document_type_code, "
            "doc_title) VALUES ('dst1', 'T3.pdf', 'h1', 'DST', 'TRANSFORMER DATASHEET')"
        )
        db.execute_write(
            "INSERT INTO page_text (doc_id, page_number, text_content) "
            "VALUES ('dst1', 0, 'Т3(1410-XFP-0016)')"
        )
        repo = SqliteTagRepository(db)
        repo.rebuild()
        card = TagLookupService(repo).get("T3")
        assert card is not None
        assert card.tag == "1410-XFP-0016"
        assert card.alias_of == "T3"
        assert card.service == "TRANSFORMER DATASHEET"
    finally:
        db.close()


def test_tag_repository_incremental_refresh(tmp_path) -> None:
    db = SQLiteAdapter(str(tmp_path / "incremental.db"))
    DatabaseManager(db).ensure_all()
    try:
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, doc_title, indexed_at) "
            "VALUES ('d1', 'A.pdf', 'h1', '3710-AHU-0001 SCHEMATIC', '2026-01-01')"
        )
        repo = SqliteTagRepository(db)
        assert repo.rebuild() >= 1
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, doc_title, indexed_at) "
            "VALUES ('d2', 'B.pdf', 'h2', '3710-AHU-0002 SCHEMATIC', '2026-01-02')"
        )
        assert repo.refresh_incremental() == 1
        assert TagLookupService(repo).get("3710-AHU-0002") is not None
        assert repo.refresh_incremental() == 0
    finally:
        db.close()


def test_cable_schedule_from_to_are_distinct(tmp_path) -> None:
    db = SQLiteAdapter(str(tmp_path / "cable.db"))
    DatabaseManager(db).ensure_all()
    try:
        db.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, document_type_code, "
            "doc_title) VALUES ('log1', 'C.pdf', 'h1', 'LOG', 'CABLE LOG')"
        )
        text = "\n".join(
            [
                "CABLE MARKING",
                "TRACK. INITIAL SWITCHING",
                "TRACK. FINAL SWITCHING",
                "1",
                "К-1.1",
                "ШК4-R2",
                "SHK4-R2",
                "0001.BIALS.1.4-5",
                "КПСЭнг(А)-FRLS",
                "1x2x0.75",
                "7",
            ]
        )
        db.execute_write(
            "INSERT INTO page_text (doc_id, page_number, text_content) "
            "VALUES ('log1', 0, ?)",
            (text,),
        )
        repo = SqliteTagRepository(db)
        repo.rebuild()
        card = TagLookupService(repo).get("К-1.1")
        assert card is not None
        assert card.cable_from == "ШК4-R2"
        assert card.cable_to == "0001.BIALS.1.4-5"
        assert card.cable_brand == "КПСЭнг(А)-FRLS"
        assert card.cable_size == "1x2x0.75"
    finally:
        db.close()


def test_fallback_evidence_is_per_document_not_global(tmp_path) -> None:
    db = SQLiteAdapter(str(tmp_path / "tag_revisions.db"))
    DatabaseManager(db).ensure_all()
    try:
        for index in (1, 4):
            doc_id = f"rev{index}"
            db.execute_write(
                "INSERT INTO documents (doc_id, file_path, file_hash, document_type_code, "
                "doc_title) VALUES (?, ?, ?, ?, ?)",
                (doc_id, f"TDM\\1800-0000-220-LST-002-{index}.pdf", f"h{index}", "LST", "DOORS LIST"),
            )
            text = "1550-BLD-001 Door list 1550-DRS-0001"
            db.execute_write(
                "INSERT INTO page_text (doc_id, page_number, text_content) "
                "VALUES (?, 2, ?)",
                (doc_id, text),
            )
        repo = SqliteTagRepository(db)
        repo.rebuild()
        for doc_id in ("rev1", "rev4"):
            count = db.execute(
                "SELECT count(*) FROM tag_evidence WHERE doc_id = ?", (doc_id,)
            )[0][0]
            assert count >= 1, doc_id
    finally:
        db.close()


def test_tag_evidence_has_doc_id_index(tmp_path) -> None:
    db = SQLiteAdapter(str(tmp_path / "tag_index.db"))
    DatabaseManager(db).ensure_all()
    try:
        indexes = {
            str(row[0])
            for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'")
        }
        assert "idx_tag_evidence_doc" in indexes
        assert "idx_tag_relation_doc" in indexes
    finally:
        db.close()


def test_tag_search_by_type_substring_and_empty_query(tmp_path) -> None:
    db = SQLiteAdapter(str(tmp_path / "tag_search.db"))
    DatabaseManager(db).ensure_all()
    try:
        for tag, type_code in (
            ("1550-CC-0001", "CC"),
            ("1550-CC-0002", "CC"),
            ("1550-XV-0008", "XV"),
        ):
            db.execute_write(
                "INSERT INTO tag_entity (tag, kind, type_code, updated_at) "
                "VALUES (?, 'instrument', ?, 'now')",
                (tag, type_code),
            )
        repo = SqliteTagRepository(db)
        items, total = repo.search_tags("CC", limit=10)
        assert total == 2
        assert {item.tag for item in items} == {"1550-CC-0001", "1550-CC-0002"}
        items, total = repo.search_tags("0008", limit=10)
        assert total == 1
        assert items[0].tag == "1550-XV-0008"
        items, total = repo.search_tags("", limit=10)
        assert total == 3
        assert {item.tag for item in items} == {
            "1550-CC-0001",
            "1550-CC-0002",
            "1550-XV-0008",
        }
    finally:
        db.close()


def test_tag_search_accepts_large_page_size(tmp_path) -> None:
    db = SQLiteAdapter(str(tmp_path / "tag_pages.db"))
    DatabaseManager(db).ensure_all()
    try:
        for index in range(120):
            db.execute_write(
                "INSERT INTO tag_entity (tag, kind, type_code, updated_at) "
                "VALUES (?, 'instrument', 'CC', 'now')",
                (f"1550-CC-{index:04d}",),
            )
        items, total = SqliteTagRepository(db).search_tags("", limit=500)
        assert total == 120
        assert len(items) == 120
    finally:
        db.close()
