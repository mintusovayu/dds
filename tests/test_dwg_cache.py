"""Atomic filesystem cache tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dds_core.infrastructure.file_dwg_artifact_cache import FileDwgArtifactCache
from tests.dwg.helpers import make_artifact


def test_cache_roundtrip_and_content_address(tmp_path: Path) -> None:
    cache = FileDwgArtifactCache(tmp_path)
    artifact = make_artifact()
    cache.put(artifact)
    path = tmp_path / artifact.file.sha256[:2] / artifact.file.sha256 / "v4.json"
    assert path.is_file()
    assert cache.get(artifact.file.sha256) == artifact
    assert not list(tmp_path.rglob(".artifact-*.tmp"))


def test_cache_corrupt_is_miss(tmp_path: Path) -> None:
    cache = FileDwgArtifactCache(tmp_path)
    artifact = make_artifact()
    path = tmp_path / artifact.file.sha256[:2] / artifact.file.sha256 / "v4.json"
    path.parent.mkdir(parents=True)
    path.write_text("{not-json", encoding="utf-8")
    assert cache.get(artifact.file.sha256) is None


def test_cache_rejects_invalid_sha(tmp_path: Path) -> None:
    cache = FileDwgArtifactCache(tmp_path)
    with pytest.raises(ValueError):
        cache.get("../escape")
    with pytest.raises(ValueError):
        cache.put(make_artifact(sha256="bad"))


def test_cache_version_mismatch_is_miss(tmp_path: Path) -> None:
    cache = FileDwgArtifactCache(tmp_path, extractor_version=5)
    artifact = make_artifact()
    FileDwgArtifactCache(tmp_path).put(artifact)
    assert cache.get(artifact.file.sha256) is None


def test_cache_does_not_accept_foreign_sha(tmp_path: Path) -> None:
    cache = FileDwgArtifactCache(tmp_path)
    artifact = make_artifact(sha256="a" * 64)
    path = tmp_path / ("a" * 2) / ("a" * 64) / "v4.json"
    path.parent.mkdir(parents=True)
    payload = json.loads(json.dumps(artifact.__dict__, default=str))
    # A malformed payload is a miss, never an exception to the caller.
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert cache.get("a" * 64) is None


def test_cache_rejects_non_positive_version(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        FileDwgArtifactCache(tmp_path, extractor_version=0)


def test_missing_cache_is_miss(tmp_path: Path) -> None:
    assert FileDwgArtifactCache(tmp_path).get("b" * 64) is None


def test_cache_rejects_foreign_sha_payload(tmp_path: Path) -> None:
    from dds_core.infrastructure.dwg_artifact_codec import artifact_to_payload

    cache = FileDwgArtifactCache(tmp_path)
    artifact = make_artifact(sha256="a" * 64)
    key = "b" * 64
    path = tmp_path / key[:2] / key / "v4.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(artifact_to_payload(artifact)), encoding="utf-8")
    assert cache.get(key) is None


def test_cache_version_mismatch_payload_is_miss(tmp_path: Path) -> None:
    from dds_core.infrastructure.dwg_artifact_codec import artifact_to_payload

    artifact = make_artifact()
    cache = FileDwgArtifactCache(tmp_path, extractor_version=5)
    path = tmp_path / artifact.file.sha256[:2] / artifact.file.sha256 / "v4.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(artifact_to_payload(artifact)), encoding="utf-8")
    assert cache.get(artifact.file.sha256) is None


def test_cache_write_failure_cleans_temp(tmp_path: Path, monkeypatch) -> None:

    from dds_core.infrastructure import file_dwg_artifact_cache

    cache = FileDwgArtifactCache(tmp_path)
    monkeypatch.setattr(file_dwg_artifact_cache.os, "replace", lambda *_args: (_ for _ in ()).throw(OSError("rename")))
    with pytest.raises(OSError):
        cache.put(make_artifact())
    assert not list(tmp_path.rglob(".artifact-*.tmp"))
