"""Базовые сценарии ModuleLifecycle без реальных расширений."""

from __future__ import annotations

from types import SimpleNamespace

from dds_core.application.module_lifecycle import ModuleLifecycle
from dds_core.domain import config
from dds_core.domain.models import DocumentInfo, ModuleManifest, ModuleStatus, ScanPhase


def _manifest(name: str) -> ModuleManifest:
    return ModuleManifest(
        module_name=name,
        version="1.0",
        api_version="1",
        entry_point=f"{name}.Module",
        scan_phase=ScanPhase.SECONDARY,
    )


class _DB:
    def get_db_path(self) -> str:
        return ":memory:"

    def execute(self, sql, params=()):
        return []


class _Loader:
    def __init__(self, manifests=None, fail=False) -> None:
        self.manifests = manifests or []
        self.fail = fail
        self.loaded: list[str] = []
        self.statuses: list[tuple[str, str, str]] = []
        self.unloaded: list[str] = []

    def scan_modules_directory(self):
        return self.manifests

    def load_module(self, manifest, config):
        if self.fail:
            raise RuntimeError("boom")
        self.loaded.append(manifest.module_name)

    def get_loaded_modules(self):
        return {name: SimpleNamespace() for name in self.loaded}

    def unload_module(self, name):
        self.unloaded.append(name)

    def update_module_status(self, name, status, message):
        self.statuses.append((name, status.value, message))


class _Checker:
    def __init__(self, errors=None) -> None:
        self.errors = errors or []

    def validate_all(self, manifests):
        return manifests, self.errors


class _Bus:
    def __init__(self) -> None:
        self.events: list[object] = []

    def publish(self, event) -> None:
        self.events.append(event)


def _lifecycle(loader: _Loader, checker: _Checker) -> tuple[ModuleLifecycle, _Bus]:
    bus = _Bus()
    return (
        ModuleLifecycle(_DB(), "", "1.0.0", bus, loader=loader, checker=checker),
        bus,
    )


def test_no_modules() -> None:
    lifecycle, _ = _lifecycle(_Loader(), _Checker())
    assert lifecycle.initialize_all({}) == ([], [])


def test_dependency_errors_abort_loading() -> None:
    loader = _Loader([_manifest("a")])
    lifecycle, _ = _lifecycle(loader, _Checker(["bad dependency"]))
    loaded, errors = lifecycle.initialize_all({})
    assert loaded == []
    assert errors == ["bad dependency"]
    assert loader.loaded == []


def test_success_publishes_module_loaded() -> None:
    loader = _Loader([_manifest("a")])
    lifecycle, bus = _lifecycle(loader, _Checker())
    loaded, errors = lifecycle.initialize_all({})
    assert loaded == ["a"]
    assert errors == []
    assert bus.events[0].event_type == "module.loaded"


def test_failure_updates_status_and_publishes_event(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config, "MODULE_LOAD_RETRY_COUNT", 1)
    loader = _Loader([_manifest("a")], fail=True)
    lifecycle, bus = _lifecycle(loader, _Checker())
    loaded, errors = lifecycle.initialize_all({})
    assert loaded == []
    assert errors and "boom" in errors[0]
    assert loader.statuses[0][1] == "error"
    assert bus.events[0].event_type == "module.load_failed"


def test_shutdown_delegates_to_loader() -> None:
    loader = _Loader()
    loader.loaded = ["a"]
    lifecycle, _ = _lifecycle(loader, _Checker())
    lifecycle.shutdown_all()
    assert loader.unloaded == ["a"]


def test_get_module_status_valid_invalid_missing() -> None:
    class _StatusDB:
        def __init__(self, rows):
            self.rows = rows

        def execute(self, sql, params=()):
            return self.rows

    lifecycle, _ = _lifecycle(_Loader(), _Checker())
    lifecycle._db = _StatusDB([("active",)])
    assert lifecycle.get_module_status("m") == ModuleStatus.ACTIVE
    lifecycle._db = _StatusDB([("broken",)])
    assert lifecycle.get_module_status("m") == ModuleStatus.REMOVED
    lifecycle._db = _StatusDB([])
    assert lifecycle.get_module_status("m") == ModuleStatus.REMOVED


def test_get_all_module_info_maps_status_and_phase() -> None:
    class _InfoDB:
        def execute(self, sql, params=()):
            return [
                ("ok", "1.0", "1", "active", "primary", "ok"),
                ("bad", "1.0", "1", "broken", "broken", "bad"),
            ]

    lifecycle, _ = _lifecycle(_Loader(), _Checker())
    lifecycle._db = _InfoDB()
    infos = lifecycle.get_all_module_info()
    assert infos["ok"].status == ModuleStatus.ACTIVE
    assert infos["ok"].scan_phase == ScanPhase.PRIMARY
    assert infos["bad"].status == ModuleStatus.REMOVED
    assert infos["bad"].scan_phase == ScanPhase.SECONDARY


class _Processor:
    def __init__(self, ids, fail=False):
        self.ids = ids
        self.fail = fail
        self.processed = []
        self.shutdown = False

    def filter_documents(self, documents):
        _ = documents
        return self.ids

    def process_document(self, *, doc_id, file_path, file_hash):
        _ = (file_path, file_hash)
        if self.fail:
            raise RuntimeError("boom")
        self.processed.append(doc_id)

    def request_shutdown(self):
        self.shutdown = True


def _doc(doc_id):
    return DocumentInfo(doc_id=doc_id, file_path=f"{doc_id}.pdf", file_hash="h")


def test_secondary_scan_empty_and_missing() -> None:
    lifecycle, _ = _lifecycle(_Loader(), _Checker())
    assert lifecycle._run_secondary_scan_for_module("m", _Processor([]), []) == 0

    processor = _Processor(["d1", "missing"])
    progress = []
    result = lifecycle._run_secondary_scan_for_module(
        "m", processor, [_doc("d1")], on_progress=lambda *args: progress.append(args)
    )
    assert result == 1
    assert processor.processed == ["d1"]
    assert progress


def test_secondary_scan_deactivates_after_consecutive_errors(monkeypatch) -> None:
    monkeypatch.setattr(config, "MAX_CONSECUTIVE_ERRORS", 2)
    loader = _Loader()
    lifecycle, bus = _lifecycle(loader, _Checker())
    processor = _Processor(["d1", "d2"], fail=True)

    result = lifecycle._run_secondary_scan_for_module("m", processor, [_doc("d1"), _doc("d2")])

    assert result == 0
    assert processor.shutdown is True
    assert loader.statuses
    assert any(event.event_type == "module.error" for event in bus.events)
