"""Тесты делегирующих методов ScanOrchestrator."""

from __future__ import annotations

from types import SimpleNamespace

from dds_core.application.scan.scan_orchestrator import ScanOrchestrator
from dds_core.domain.models import ScanProgress, ScanStatus


def _obj(**attrs):
    obj = object.__new__(ScanOrchestrator)
    defaults = {"_secondary": SimpleNamespace(is_active=lambda: False)}
    for name, value in {**defaults, **attrs}.items():
        setattr(obj, name, value)
    return obj


class _Bus:
    def __init__(self) -> None:
        self.events: list[object] = []

    def publish(self, event) -> None:
        self.events.append(event)


def test_cancel_scan_publishes_and_cancels_pipeline() -> None:
    class _Pipeline:
        cancelled = 0

        def cancel(self) -> None:
            self.cancelled += 1

    pipeline = _Pipeline()
    bus = _Bus()
    obj = _obj(
        _cancel_requested=False,
        _current_pipeline=pipeline,
        _event_bus=bus,
        _current_correlation_id="c",
        _current_scan_id=7,
    )
    obj.cancel_scan()
    assert obj._cancel_requested is True
    assert pipeline.cancelled == 1
    assert bus.events[0].event_type == "scan.cancel_requested"


def test_cancel_scan_without_pipeline_sets_flag() -> None:
    obj = _obj(_cancel_requested=False, _current_pipeline=None)
    obj.cancel_scan()
    assert obj._cancel_requested is False
    assert obj._cancel_pending is True


def test_scan_status_delegates() -> None:
    progress = ScanProgress(phase=ScanStatus.RUNNING, status=ScanStatus.RUNNING)
    service = SimpleNamespace(get_status=lambda _pipeline, _last: progress)
    obj = _obj(_scan_status_service=service, _current_pipeline="p", _last_scan_progress=None)
    assert obj.get_scan_status() is progress


def test_reset_stale_and_index_cache_delegate() -> None:
    calls = []
    service = SimpleNamespace(
        reset_stale=lambda: calls.append("reset"),
        get_cached_index_status=lambda rd: calls.append(rd) or "cached",
        refresh_index_status=lambda rd, force=False: (rd, force),
    )
    obj = _obj(_scan_status_service=service, _index_status_service=service)
    obj.reset_stale_running_scans()
    assert obj.get_cached_index_status("/rd") == "cached"
    assert obj.refresh_index_status("/rd", force=True) == ("/rd", True)
    assert calls == ["reset", "/rd"]


def test_refresh_metadata_without_service() -> None:
    assert _obj(_document_metadata_service=None).refresh_document_metadata() is None


def test_refresh_metadata_delegates() -> None:
    service = SimpleNamespace(update_all_documents=lambda: 4)
    assert _obj(_document_metadata_service=service).refresh_document_metadata() == 4


def test_secondary_recovery_and_run_delegate() -> None:
    result = SimpleNamespace(scan_id=3, correlation_id="c", module_results={"m": 2})
    secondary = SimpleNamespace(
        required=lambda: True,
        run=lambda _c, _rd: result,
        is_active=lambda: False,
    )
    obj = _obj(
        _secondary=secondary,
        _current_correlation_id="old",
        _current_scan_id=0,
        _rd_directory="/rd",
        _document_relation_service=None,
    )
    assert obj.secondary_recovery_required() is True
    assert obj.run_secondary_scans() == {"m": 2}
    assert obj._current_scan_id == 3
    assert obj._current_correlation_id == "c"


def test_pool_stats_and_remove_document() -> None:
    calls = []
    obj = _obj(
        _db=SimpleNamespace(get_pool_stats=lambda: {"size": 1}),
        _indexer=SimpleNamespace(remove_document=lambda doc_id: calls.append(doc_id)),
    )
    assert obj.get_pool_stats() == {"size": 1}
    obj.remove_document("d1")
    assert calls == ["d1"]


def test_constructor_wires_services() -> None:
    state = SimpleNamespace()
    obj = ScanOrchestrator(
        db=SimpleNamespace(),
        scan_state_repository=state,
        scanner=SimpleNamespace(),
        hasher=SimpleNamespace(),
        text_extractor=SimpleNamespace(),
        indexer=SimpleNamespace(),
        module_lifecycle=SimpleNamespace(),
        event_bus=SimpleNamespace(),
        process_runner=SimpleNamespace(),
        index_plan_worker=lambda *_args, **_kwargs: None,
    )
    assert obj._scan_state_repository is state
    assert obj._current_pipeline is None
    assert obj._current_scan_id == 0
    assert obj._cancel_requested is False
    assert obj._last_scan_progress is None
    assert obj._scan_status_service is not None
    assert obj._index_status_service is not None
