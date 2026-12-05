"""Тесты кэша IndexStatusService."""

from __future__ import annotations

import time
from types import SimpleNamespace

from dds_core.application import index_status_service as iss
from dds_core.application.index_status_service import IndexStatusService
from dds_core.domain.models import IndexState, IndexStatus, ScanError, ScanErrorCode


def _service() -> IndexStatusService:
    return IndexStatusService(
        scanner=SimpleNamespace(),
        hasher=SimpleNamespace(),
        indexer=SimpleNamespace(),
        scan_state_repository=SimpleNamespace(),
    )


def _status(state=IndexState.FULLY_INDEXED) -> IndexStatus:
    return IndexStatus(state=state, total_files_in_directory=1)


def test_cached_unknown_when_empty() -> None:
    service = _service()
    result = service.get_cached_index_status("/rd")
    assert result.state == IndexState.UNKNOWN
    assert result.search_available is False


def test_cached_returns_fresh_value(monkeypatch) -> None:
    service = _service()
    cached = _status()
    service._index_status_cache = cached
    service._index_status_at = time.monotonic()
    monkeypatch.setattr(iss.config, "INDEX_STATUS_CACHE_TTL_SECONDS", 300)
    assert service.get_cached_index_status("/rd") is cached


def test_cached_expires(monkeypatch) -> None:
    service = _service()
    service._index_status_cache = _status()
    service._index_status_at = time.monotonic() - 1000
    monkeypatch.setattr(iss.config, "INDEX_STATUS_CACHE_TTL_SECONDS", 1)
    assert service.get_cached_index_status("/rd").state == IndexState.UNKNOWN


def test_refresh_calculates_and_caches(monkeypatch) -> None:
    service = _service()
    calculated = _status()
    calls = []
    monkeypatch.setattr(
        service, "_calculate_index_status", lambda rd: calls.append(rd) or calculated
    )
    assert service.refresh_index_status("/rd") is calculated
    assert calls == ["/rd"]
    assert service.get_cached_index_status("/rd") is calculated


def test_refresh_respects_min_interval(monkeypatch) -> None:
    service = _service()
    first = _status()
    second = _status(IndexState.EMPTY)
    calls = []
    monkeypatch.setattr(service, "_calculate_index_status", lambda rd: calls.append(rd) or first)
    service.refresh_index_status("/rd")
    monkeypatch.setattr(service, "_calculate_index_status", lambda rd: calls.append(rd) or second)
    monkeypatch.setattr(iss.config, "INDEX_STATUS_MIN_REFRESH_INTERVAL_SECONDS", 300)
    assert service.refresh_index_status("/rd") is first
    assert service.refresh_index_status("/rd", force=True) is second
    assert calls == ["/rd", "/rd"]


class _Scanner:
    def __init__(self, files, infos=None, fail=False):
        self.files = files
        self.infos = infos or {}
        self.fail = fail

    def scan_directory(self, _rd):
        if self.fail:
            raise OSError("unavailable")
        return self.files

    def get_relative_path(self, path, _rd):
        return path

    def get_file_info(self, path):
        return self.infos.get(path, {"file_size": 1, "last_modified": "t"})


class _StateRepo:
    def __init__(self, rows, has_docs=True):
        self.rows = rows
        self.has_docs = has_docs

    def indexed_hash_rows(self):
        return self.rows

    def has_documents(self):
        return self.has_docs

    def last_scan_state(self):
        return (1, "primary", "completed", 0, 0, "", 0)


class _Hasher:
    def __init__(self, hashes):
        self.hashes = hashes

    def compute_hash(self, path):
        return self.hashes[path]


class _Indexer:
    def __init__(self, hashes):
        self.hashes = hashes

    def get_document_by_hash(self, value):
        return object() if value in self.hashes else None


def _calculate(scanner, rows, hashes, has_docs=True, error_repo=None):
    return IndexStatusService(
        scanner=scanner,
        hasher=_Hasher(hashes),
        indexer=_Indexer(set(hashes.values())),
        scan_state_repository=_StateRepo(rows, has_docs),
        scan_error_repository=error_repo,
    )._calculate_index_status("/rd")


def test_calculate_scanner_failure() -> None:
    result = _calculate(_Scanner([], fail=True), [], {})
    assert result.state == IndexState.EMPTY
    assert result.total_files_in_directory == 0


def test_calculate_empty_directory() -> None:
    result = _calculate(_Scanner([]), [], {})
    assert result.state == IndexState.NO_SOURCE_FILES


def test_calculate_fully_indexed() -> None:
    scanner = _Scanner(["a.pdf"], {"a.pdf": {"file_size": 1, "last_modified": "t"}})
    result = _calculate(scanner, [("a.pdf", "h", 1, "t")], {"a.pdf": "h"})
    assert result.state == IndexState.FULLY_INDEXED
    assert result.indexed_files == 1


def test_calculate_duplicate_on_disk() -> None:
    scanner = _Scanner(["b.pdf"])
    result = _calculate(scanner, [], {"b.pdf": "h"})
    assert result.state == IndexState.NEEDS_UPDATE
    assert result.duplicate_files_on_disk == 1


def test_calculate_modified_file() -> None:
    scanner = _Scanner(
        ["a.pdf", "ok.pdf"],
        {
            "a.pdf": {"file_size": 2, "last_modified": "new"},
            "ok.pdf": {"file_size": 1, "last_modified": "t"},
        },
    )
    rows = [("a.pdf", "old", 1, "old"), ("ok.pdf", "h", 1, "t")]
    result = _calculate(scanner, rows, {"a.pdf": "new", "ok.pdf": "h"})
    assert result.state == IndexState.PARTIALLY_INDEXED
    assert result.modified_files == 1


class _ErrorRepo:
    def __init__(self, errors):
        self.errors = errors

    def count_by_scan(self, _scan_id):
        return len(self.errors)

    def list_by_scan(self, _scan_id, limit=100, offset=0):
        return self.errors[offset : offset + limit]


def test_calculate_excluded_file_is_not_partial() -> None:
    """Исключённый по свойствам файл не делает индекс частичным."""
    scanner = _Scanner(
        ["ok.pdf", "missing.pdf"],
        {
            "ok.pdf": {"file_size": 1, "last_modified": "t"},
            "missing.pdf": {"file_size": 0, "last_modified": "t"},
        },
    )
    error = ScanError(
        scan_id=1,
        file_path="missing.pdf",
        stage="hashing",
        error_code=ScanErrorCode.EMPTY_FILE,
        message="Файл пуст",
    )
    result = _calculate(
        scanner,
        [("ok.pdf", "h", 1, "t")],
        {"ok.pdf": "h"},
        error_repo=_ErrorRepo([error]),
    )
    assert result.state == IndexState.FULLY_INDEXED
    assert result.excluded_files == 1
    assert result.unindexed_files == 0


def test_cached_unknown_keeps_search_available_when_docs_exist() -> None:
    service = _service()
    service._scan_state_repository = SimpleNamespace(has_documents=lambda: True)
    result = service.get_cached_index_status("/rd")
    assert result.state == IndexState.UNKNOWN
    assert result.search_available is True


def test_refreshing_flag_is_set_only_during_calculation(monkeypatch) -> None:
    service = _service()
    seen: list[bool] = []

    def calculate(_rd: str):
        seen.append(service.is_refreshing())
        return _status()

    monkeypatch.setattr(service, "_calculate_index_status", calculate)
    assert service.is_refreshing() is False
    service.refresh_index_status("/rd", force=True)
    assert seen == [True]
    assert service.is_refreshing() is False


class _ScanErrorRepo:
    def __init__(self, by_scan):
        self.by_scan = by_scan

    def count_by_scan(self, scan_id):
        return len(self.by_scan.get(scan_id, []))

    def list_by_scan(self, scan_id, limit=100, offset=0):
        return self.by_scan.get(scan_id, [])[offset : offset + limit]


class _SecondaryStateRepo(_StateRepo):
    def last_scan_state(self):
        return (2, "secondary", "completed", 0, 0, "", 0)

    def last_scan_state_for_phase(self, phase):
        return (1, "primary", "completed_with_errors", 0, 0, "", 0) if phase == "primary" else None


def test_excluded_files_come_from_primary_scan_after_secondary() -> None:
    scanner = _Scanner(
        ["ok.pdf", "too_big.pdf"],
        {
            "ok.pdf": {"file_size": 1, "last_modified": "t"},
            "too_big.pdf": {"file_size": 600_000_000, "last_modified": "t"},
        },
    )
    error = ScanError(
        scan_id=1,
        file_path="too_big.pdf",
        stage="indexing",
        error_code=ScanErrorCode.TOO_BIG,
        message="too big",
    )
    repo = _SecondaryStateRepo([("ok.pdf", "h", 1, "t"), ("too_big.pdf", "h2", 1, "t")])
    service = IndexStatusService(
        scanner=scanner,
        hasher=_Hasher({"ok.pdf": "h", "too_big.pdf": "h2"}),
        indexer=_Indexer({"h", "h2"}),
        scan_state_repository=repo,
        scan_error_repository=_ScanErrorRepo({1: [error], 2: []}),
    )
    result = service._calculate_index_status("/rd")
    assert result.excluded_files == 1
    assert result.unindexed_files == 0
    assert result.state == IndexState.FULLY_INDEXED
