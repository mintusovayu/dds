"""Прогресс внутри secondary-этапов."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from dds_core.application.secondary_scan_service import SecondaryScanService
from dds_core.domain.events import ScanSecondaryProgressUpdated


class _Records:
    def indexed_documents(self):
        return [("d1", "a.pdf"), ("d2", "b.pdf")]

    def create(self, _phase):
        return 7

    def complete(self, _scan_id, _progress):
        return None


class _State:
    pass


class _Relation:
    def rebuild(self, on_progress=None):
        if on_progress is not None:
            on_progress(1, 2)
            on_progress(2, 2)
        return {}


class _Native:
    def rebuild(self, on_progress=None):
        if on_progress is not None:
            on_progress(1, 1)
        return {"native": 1, "matched": 1}


class _Modules:
    def run_secondary_scans(self, docs, on_progress=None):
        _ = (docs, on_progress)
        return {}


def test_secondary_reports_document_level_progress() -> None:
    events = []

    service = SecondaryScanService(
        records=_Records(),  # type: ignore[arg-type]
        state_repository=_State(),  # type: ignore[arg-type]
        metadata_service=None,
        relation_service=_Relation(),  # type: ignore[arg-type]
        native_service=_Native(),  # type: ignore[arg-type]
        module_lifecycle=_Modules(),  # type: ignore[arg-type]
        event_bus=SimpleNamespace(publish=events.append),  # type: ignore[arg-type]
    )
    service.run("corr", "/rd")

    progress = [event for event in events if isinstance(event, ScanSecondaryProgressUpdated)]
    relation = [
        (event.processed_documents, event.total_documents)
        for event in progress
        if event.stage == "document_relations"
    ]
    native = [
        (event.processed_documents, event.total_documents)
        for event in progress
        if event.stage == "native_files"
    ]
    assert (1, 2) in relation
    assert (2, 2) in relation
    assert (1, 1) in native or (1, 2) in native


def test_secondary_skips_relation_rebuild_when_not_pending() -> None:
    class _RelationDone:
        def __init__(self) -> None:
            self.calls = 0

        def has_pending_documents(self) -> bool:
            return False

        def rebuild(self, on_progress=None):
            _ = on_progress
            self.calls += 1
            return {}

    relation = _RelationDone()
    service = SecondaryScanService(
        records=_Records(),  # type: ignore[arg-type]
        state_repository=_State(),  # type: ignore[arg-type]
        metadata_service=None,
        relation_service=relation,  # type: ignore[arg-type]
        native_service=None,
        module_lifecycle=_Modules(),  # type: ignore[arg-type]
        event_bus=SimpleNamespace(publish=lambda _event: None),  # type: ignore[arg-type]
    )

    service.run("corr", "/rd")

    assert relation.calls == 0


def test_secondary_publishes_terminal_event_on_error() -> None:
    from dds_core.domain.events import ScanSecondaryCompleted

    class _BrokenMetadata:
        def update_all_documents(self) -> int:
            raise RuntimeError("boom")

    events = []
    service = SecondaryScanService(
        records=_Records(),  # type: ignore[arg-type]
        state_repository=_State(),  # type: ignore[arg-type]
        metadata_service=_BrokenMetadata(),  # type: ignore[arg-type]
        relation_service=None,
        native_service=None,
        module_lifecycle=_Modules(),  # type: ignore[arg-type]
        event_bus=SimpleNamespace(publish=events.append),  # type: ignore[arg-type]
    )
    with pytest.raises(RuntimeError, match="boom"):
        service.run("corr", "/rd")
    completed = [event for event in events if isinstance(event, ScanSecondaryCompleted)]
    assert completed
    assert completed[-1].status == "error"


def test_secondary_respects_cancel_check() -> None:
    from dds_core.domain.events import ScanSecondaryCompleted

    class _RecordsDone:
        completed = None

        def indexed_documents(self):
            return [("d1", "a.pdf")]

        def create(self, _phase):
            return 8

        def complete(self, _scan_id, progress):
            self.completed = progress

    class _Metadata:
        called = False

        def update_all_documents(self) -> int:
            self.called = True
            return 1

    records = _RecordsDone()
    metadata = _Metadata()
    events = []
    service = SecondaryScanService(
        records=records,  # type: ignore[arg-type]
        state_repository=_State(),  # type: ignore[arg-type]
        metadata_service=metadata,  # type: ignore[arg-type]
        relation_service=None,
        native_service=None,
        module_lifecycle=_Modules(),  # type: ignore[arg-type]
        event_bus=SimpleNamespace(publish=events.append),  # type: ignore[arg-type]
        cancel_check=lambda: True,
    )
    service.run("corr", "/rd")
    assert metadata.called is False
    completed = [e for e in events if isinstance(e, ScanSecondaryCompleted)]
    assert completed and completed[-1].status == "interrupted"
    assert records.completed is not None
    assert records.completed.status.value == "interrupted"


def test_secondary_progress_is_throttled_but_keeps_final() -> None:
    events = []

    class _NativeMany:
        def rebuild(self, on_progress=None):
            if on_progress is not None:
                for i in range(1000):
                    on_progress(i, 1000)
            return {"native": 1, "matched": 1}

    service = SecondaryScanService(
        records=_Records(),  # type: ignore[arg-type]
        state_repository=_State(),  # type: ignore[arg-type]
        metadata_service=None,
        relation_service=None,
        native_service=_NativeMany(),  # type: ignore[arg-type]
        module_lifecycle=_Modules(),  # type: ignore[arg-type]
        event_bus=SimpleNamespace(publish=events.append),  # type: ignore[arg-type]
    )
    service.run("corr", "/rd")
    native = [
        event
        for event in events
        if isinstance(event, ScanSecondaryProgressUpdated) and event.stage == "native_files"
    ]
    assert len(native) < 200
    assert native[-1].processed_documents == native[-1].total_documents
