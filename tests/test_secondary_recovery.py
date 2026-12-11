"""Восстановление вторичной фазы после частичного скана."""

from __future__ import annotations

import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_core.application.scan.scan_orchestrator import ScanOrchestrator
from dds_core.application.scan.scan_records import ScanRecordService
from dds_core.application.scan.scan_secondary import SecondaryScanCoordinator
from dds_core.application.secondary_scan_service import SecondaryScanService
from dds_core.domain.models import ScanPhase, ScanStatus
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_metadata_repository import (
    SqliteDocumentMetadataRepository,
)
from dds_core.infrastructure.sqlite_scan_state_repository import (
    SqliteScanStateRepository,
)


class _State:
    def __init__(self, has_docs: bool = True, last=None) -> None:
        self._has_docs = has_docs
        self._last = last

    def has_documents(self) -> bool:
        return self._has_docs

    def last_scan_state(self):
        return self._last


class _Pending:
    def __init__(self, pending: bool) -> None:
        self._pending = pending

    def has_pending_documents(self) -> bool:
        return self._pending


def _orchestrator(state: _State, meta=None, rel=None) -> ScanOrchestrator:
    obj = object.__new__(ScanOrchestrator)
    obj._scan_state_repository = state  # type: ignore[assignment]
    obj._document_metadata_service = meta
    obj._document_relation_service = rel
    obj._scan_records = ScanRecordService(state)  # type: ignore[arg-type]
    obj._secondary = SecondaryScanCoordinator(
        records=obj._scan_records,
        state_repository=state,  # type: ignore[arg-type]
        metadata_service=meta,
        relation_service=rel,
        native_service=None,
        module_lifecycle=SimpleNamespace(),  # type: ignore[arg-type]
        event_bus=SimpleNamespace(),  # type: ignore[arg-type]
        cancel_check=lambda: False,
    )
    return obj


def test_no_documents_means_no_recovery() -> None:
    assert not _orchestrator(_State(has_docs=False)).secondary_recovery_required()


@pytest.mark.parametrize(
    "meta,rel,last,expected",
    [
        (_Pending(True), None, None, True),
        (None, _Pending(True), None, True),
        (
            _Pending(False),
            _Pending(False),
            (1, ScanPhase.PRIMARY.value, ScanStatus.COMPLETED.value, 0, 0, "", 0),
            False,
        ),
        (
            _Pending(False),
            _Pending(False),
            (2, ScanPhase.SECONDARY.value, ScanStatus.INTERRUPTED.value, 0, 0, "", 0),
            True,
        ),
        (
            _Pending(False),
            _Pending(False),
            (2, ScanPhase.SECONDARY.value, ScanStatus.COMPLETED.value, 0, 0, "", 0),
            False,
        ),
    ],
)
def test_recovery_required_matrix(meta, rel, last, expected) -> None:
    assert (
        _orchestrator(_State(last=last), meta=meta, rel=rel).secondary_recovery_required()
        is expected
    )


def test_secondary_scan_is_persisted(tmp_path: Path) -> None:
    adapter = SQLiteAdapter(str(tmp_path / "secondary.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        repo = SqliteScanStateRepository(adapter)
        obj = object.__new__(ScanOrchestrator)
        obj._scan_state_repository = repo  # type: ignore[assignment]
        obj._scan_records = ScanRecordService(repo)
        obj._current_correlation_id = ""
        obj._current_scan_id = 0
        obj._rd_directory = ""
        obj._document_metadata_service = None
        obj._document_relation_service = None
        obj._native_file_service = None

        def _publish(event):
            _ = event

        def _run_modules(docs, on_progress):
            _ = docs, on_progress
            return {}

        obj._event_bus = SimpleNamespace(publish=_publish)
        obj._module_lifecycle = SimpleNamespace(run_secondary_scans=_run_modules)
        obj._secondary = SecondaryScanCoordinator(
            records=obj._scan_records,
            state_repository=repo,
            metadata_service=None,
            relation_service=None,
            native_service=None,
            module_lifecycle=obj._module_lifecycle,
            event_bus=obj._event_bus,
            cancel_check=lambda: False,
        )

        result = obj.run_secondary_scans()

        assert result == {}
        state = repo.last_scan_state()
        assert state is not None
        assert state[1] == ScanPhase.SECONDARY.value
        assert state[2] == ScanStatus.COMPLETED.value
    finally:
        adapter.close()


def test_metadata_pending_detection(tmp_path: Path) -> None:
    adapter = SQLiteAdapter(str(tmp_path / "meta.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        repo = SqliteDocumentMetadataRepository(adapter)
        adapter.execute_write(
            "INSERT INTO documents (doc_id, file_path, file_hash, file_size, "
            "page_count, indexed_at, last_modified) VALUES ('d','a.pdf','h',1,1,'','')"
        )
        assert repo.has_pending_documents()
        adapter.execute_write(
            "UPDATE documents SET object_code='1000', discipline_code='214', "
            "document_type_code='DTL', unmatched_flag=0 WHERE doc_id='d'"
        )
        assert not repo.has_pending_documents()
    finally:
        adapter.close()


def _run_secondary_none(_docs, **kwargs):
    _ = kwargs
    return {}


def test_secondary_emits_stage_progress(tmp_path: Path) -> None:
    """Вторичная фаза публикует этапы metadata/relations/native."""
    adapter = SQLiteAdapter(str(tmp_path / "secondary-progress.db"))
    events: list[object] = []
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,page_count,indexed_at,last_modified) "
            "VALUES ('d1','a.pdf','h1',1,1,'',''), ('d2','b.pdf','h2',1,1,'','')"
        )
        repo = SqliteScanStateRepository(adapter)
        service = SecondaryScanService(
            records=ScanRecordService(repo),
            state_repository=repo,
            metadata_service=SimpleNamespace(update_all_documents=lambda: 2),
            relation_service=SimpleNamespace(rebuild=lambda: {}),
            native_service=SimpleNamespace(rebuild=lambda: {"native": 0, "matched": 0}),
            module_lifecycle=SimpleNamespace(run_secondary_scans=_run_secondary_none),
            event_bus=SimpleNamespace(publish=events.append),
        )
        result = service.run("corr", "/rd")
        assert result.module_results == {}
        stages = [
            getattr(event, "stage", "")
            for event in events
            if getattr(event, "event_type", "") == "scan.secondary.progress"
        ]
        assert "metadata_update" in stages
        assert "document_relations" in stages
        assert "native_files" in stages
        completed = [
            e for e in events if getattr(e, "event_type", "") == "scan.secondary.completed"
        ]
        assert len(completed) == 1
    finally:
        adapter.close()


def test_secondary_check_is_cached_and_invalidated() -> None:
    class _CountingPending:
        def __init__(self) -> None:
            self.calls = 0

        def has_pending_documents(self) -> bool:
            self.calls += 1
            return True

    pending = _CountingPending()
    obj = _orchestrator(_State(), meta=pending, rel=None)
    coordinator = obj._secondary
    coordinator._required_lock = threading.Lock()
    coordinator.required_at = 0.0
    coordinator.required_value = False
    assert obj.secondary_recovery_required() is True
    assert obj.secondary_recovery_required() is True
    assert pending.calls == 1
    obj._invalidate_secondary_required_cache()
    assert obj.secondary_recovery_required() is True
    assert pending.calls == 2


def test_completed_secondary_skips_pending_anti_join() -> None:
    class _StateCompleted:
        def has_documents(self) -> bool:
            return True

        def last_scan_state(self):
            return (9, "secondary", "completed", 154060, 154060, "", 0)

    class _Pending:
        def has_pending_documents(self) -> bool:
            return True

    service = SecondaryScanService(
        records=SimpleNamespace(),
        state_repository=_StateCompleted(),  # type: ignore[arg-type]
        metadata_service=_Pending(),  # type: ignore[arg-type]
        relation_service=_Pending(),  # type: ignore[arg-type]
        native_service=None,
        module_lifecycle=SimpleNamespace(),  # type: ignore[arg-type]
        event_bus=SimpleNamespace(),  # type: ignore[arg-type]
    )
    assert service.required() is False
