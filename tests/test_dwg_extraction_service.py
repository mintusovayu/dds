"""DWG extraction service: cache, limits, consistency and concurrency."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from dds_core.application.dwg_extraction_service import (
    DwgArtifactInvalidError,
    DwgExtractionError,
    DwgExtractionService,
    DwgFileTooLargeError,
)
from dds_core.domain.dwg import DwgArtifact, DwgExtractorError, DwgLimits
from tests.dwg.helpers import make_artifact


class FakeHasher:
    def __init__(self, value: str = "a" * 64) -> None:
        self.value = value
        self.calls = 0

    def compute_hash(self, file_path: str) -> str:
        self.calls += 1
        return self.value


class FakeCache:
    extractor_version = 4

    def __init__(self) -> None:
        self.items: dict[str, DwgArtifact] = {}
        self.gets = 0
        self.puts = 0

    def get(self, file_sha256: str) -> DwgArtifact | None:
        self.gets += 1
        return self.items.get(file_sha256)

    def put(self, artifact: DwgArtifact) -> None:
        self.puts += 1
        self.items[artifact.file.sha256] = artifact


class FakeExtractor:
    extractor_version = 4

    def __init__(self, artifact: DwgArtifact | None = None, delay: float = 0) -> None:
        self.artifact = artifact or make_artifact()
        self.delay = delay
        self.calls = 0

    def extract(self, path: str, *, limits: DwgLimits) -> DwgArtifact:
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        return self.artifact


def _service(tmp_path: Path, extractor=None, cache=None, hasher=None, **limits) -> DwgExtractionService:
    artifact = make_artifact()
    source = tmp_path / "source.dwg"
    source.write_bytes(b"x" * artifact.file.size_bytes)
    return DwgExtractionService(
        extractor=extractor or FakeExtractor(artifact),
        cache=cache or FakeCache(),
        hasher=hasher or FakeHasher(artifact.file.sha256),
        limits=DwgLimits(**limits),
    )


def test_cache_hit_does_not_call_extractor(tmp_path: Path) -> None:
    cache = FakeCache()
    artifact = make_artifact()
    cache.items[artifact.file.sha256] = artifact
    extractor = FakeExtractor()
    service = _service(tmp_path, extractor=extractor, cache=cache)
    assert service.extract(str(tmp_path / "source.dwg")) == artifact
    assert extractor.calls == 0
    assert cache.gets == 1


def test_cache_miss_extracts_once_and_stores(tmp_path: Path) -> None:
    cache = FakeCache()
    extractor = FakeExtractor()
    service = _service(tmp_path, extractor=extractor, cache=cache)
    first = service.extract(str(tmp_path / "source.dwg"))
    second = service.extract(str(tmp_path / "source.dwg"))
    assert first == second
    assert extractor.calls == 1
    assert cache.puts == 1


def test_missing_file_and_size_limit(tmp_path: Path) -> None:
    service = _service(tmp_path)
    with pytest.raises(DwgExtractionError):
        service.extract(str(tmp_path / "missing.dwg"))
    limited = _service(tmp_path, max_file_bytes=1)
    with pytest.raises(DwgFileTooLargeError):
        limited.extract(str(tmp_path / "source.dwg"))


def test_invalid_sha_from_extractor_is_rejected(tmp_path: Path) -> None:
    bad = make_artifact(sha256="b" * 64)
    service = _service(tmp_path, extractor=FakeExtractor(bad), hasher=FakeHasher("a" * 64))
    with pytest.raises(DwgArtifactInvalidError):
        service.extract(str(tmp_path / "source.dwg"))


def test_extractor_error_is_wrapped(tmp_path: Path) -> None:
    class Broken:
        extractor_version = 4

        def extract(self, path, *, limits):
            raise DwgExtractorError("sidecar failed")

    service = _service(tmp_path, extractor=Broken())
    with pytest.raises(DwgExtractionError, match="sidecar failed"):
        service.extract(str(tmp_path / "source.dwg"))


def test_same_sha_is_extracted_once_under_concurrency(tmp_path: Path) -> None:
    cache = FakeCache()
    extractor = FakeExtractor(delay=0.05)
    service = _service(tmp_path, extractor=extractor, cache=cache)
    path = str(tmp_path / "source.dwg")
    barrier = threading.Barrier(4)

    def run() -> DwgArtifact:
        barrier.wait()
        return service.extract(path)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: run(), range(4)))
    assert all(result == results[0] for result in results)
    assert extractor.calls == 1


def test_version_contract_is_enforced(tmp_path: Path) -> None:
    class WrongExtractor(FakeExtractor):
        extractor_version = 99

    class WrongCache(FakeCache):
        extractor_version = 99

    with pytest.raises(ValueError):
        _service(tmp_path, extractor=WrongExtractor())
    with pytest.raises(ValueError):
        _service(tmp_path, cache=WrongCache())


def test_cache_read_and_write_failures_are_domain_errors(tmp_path: Path) -> None:
    class BrokenRead(FakeCache):
        def get(self, file_sha256):
            raise OSError("read")

    class BrokenWrite(FakeCache):
        def put(self, artifact):
            raise OSError("write")

    source = str(tmp_path / "source.dwg")
    with pytest.raises(DwgArtifactInvalidError, match="read"):
        _service(tmp_path, cache=BrokenRead()).extract(source)
    with pytest.raises(DwgArtifactInvalidError, match="write"):
        _service(tmp_path, cache=BrokenWrite()).extract(source)


def test_short_hasher_is_rejected(tmp_path: Path) -> None:
    service = _service(tmp_path, hasher=FakeHasher("short"))
    with pytest.raises(DwgArtifactInvalidError):
        service.extract(str(tmp_path / "source.dwg"))


def test_stat_and_hash_oserrors_are_domain_errors(tmp_path: Path, monkeypatch) -> None:
    service = _service(tmp_path)
    source = tmp_path / "source.dwg"
    from pathlib import Path as PathType

    original_stat = PathType.stat

    def broken_stat(self, *_args, **_kwargs):
        raise OSError("stat")

    try:
        monkeypatch.setattr(PathType, "stat", broken_stat)
        with pytest.raises(DwgExtractionError, match="stat"):
            service.extract(str(source))
    finally:
        monkeypatch.setattr(PathType, "stat", original_stat)

    class BrokenHasher(FakeHasher):
        def compute_hash(self, file_path: str) -> str:
            raise OSError("hash")

    service = _service(tmp_path, hasher=BrokenHasher())
    with pytest.raises(DwgExtractionError, match="hash"):
        service.extract(str(source))


def test_size_mismatch_is_rejected(tmp_path: Path) -> None:
    bad = make_artifact(size_bytes=11)
    service = _service(tmp_path, extractor=FakeExtractor(bad))
    with pytest.raises(DwgArtifactInvalidError, match="size"):
        service.extract(str(tmp_path / "source.dwg"))
