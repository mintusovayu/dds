"""Subprocess adapter tests; no real DWG required."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_core.domain.dwg import DwgExtractorError, DwgLimits
from dds_core.infrastructure.dwg_artifact_codec import artifact_to_payload
from dds_core.infrastructure.subprocess_dwg_extractor import SubprocessDwgExtractor
from tests.dwg.helpers import make_artifact


def _binary(tmp_path: Path) -> Path:
    binary = tmp_path / "bin"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    return binary


def test_extract_invokes_sidecar_with_limits(tmp_path: Path, monkeypatch) -> None:
    artifact = make_artifact()
    source = tmp_path / "source.dwg"
    source.write_bytes(b"x" * 10)
    calls: list[list[str]] = []

    def fake_run(command, **kwargs):
        calls.append(command)
        assert kwargs["timeout"] == 7
        assert kwargs["check"] is False
        return SimpleNamespace(returncode=0, stdout=json.dumps(artifact_to_payload(artifact)), stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    extractor = SubprocessDwgExtractor(str(_binary(tmp_path)))
    result = extractor.extract(str(source), limits=DwgLimits(timeout_seconds=7, max_entities=100))
    assert result == artifact
    assert calls[0][1:3] == ["--input", str(source)]
    assert "--max-entities" in calls[0]
    assert calls[0][calls[0].index("--max-entities") + 1] == "100"


def test_timeout_is_wrapped(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.dwg"
    source.write_bytes(b"x")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="sidecar", timeout=1)

    monkeypatch.setattr(subprocess, "run", timeout)
    extractor = SubprocessDwgExtractor(str(_binary(tmp_path)))
    with pytest.raises(DwgExtractorError, match="timed out"):
        extractor.extract(str(source), limits=DwgLimits(timeout_seconds=1))


def test_nonzero_exit_and_invalid_json(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.dwg"
    source.write_bytes(b"x")
    extractor = SubprocessDwgExtractor(str(_binary(tmp_path)))
    for stdout, stderr in (("", "bad file"), ("not-json", "")):
        monkeypatch.setattr(
            subprocess,
            "run",
            lambda *_args, _stdout=stdout, _stderr=stderr, **_kwargs: SimpleNamespace(
                returncode=1 if _stderr else 0, stdout=_stdout, stderr=_stderr
            ),
        )
        with pytest.raises(DwgExtractorError):
            extractor.extract(str(source), limits=DwgLimits())


def test_missing_binary_is_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        SubprocessDwgExtractor(str(tmp_path / "missing"))


def test_missing_source_is_domain_error(tmp_path: Path) -> None:
    extractor = SubprocessDwgExtractor(str(_binary(tmp_path)))
    with pytest.raises(DwgExtractorError, match="not found"):
        extractor.extract(str(tmp_path / "missing.dwg"), limits=DwgLimits())


def test_oserror_and_invalid_artifact_are_wrapped(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.dwg"
    source.write_bytes(b"x")
    extractor = SubprocessDwgExtractor(str(_binary(tmp_path)))
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("boom")),
    )
    with pytest.raises(DwgExtractorError, match="cannot start"):
        extractor.extract(str(source), limits=DwgLimits())
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="{}", stderr=""),
    )
    with pytest.raises(DwgExtractorError, match="invalid artifact"):
        extractor.extract(str(source), limits=DwgLimits())
