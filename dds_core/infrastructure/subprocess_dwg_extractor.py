"""Subprocess adapter for the Rust ``dds-dwg-extract`` sidecar."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from ..domain.dwg import (
    DWG_EXTRACTOR_VERSION,
    DwgArtifact,
    DwgContractError,
    DwgExtractorError,
    DwgLimits,
)
from .dwg_artifact_codec import artifact_from_payload


class SubprocessDwgExtractor:
    """Run one untrusted DWG through an isolated process."""

    def __init__(self, binary_path: str) -> None:
        self._binary_path = self._resolve_binary(binary_path)

    @staticmethod
    def _resolve_binary(binary_path: str) -> str:
        configured = Path(binary_path).expanduser()
        if configured.is_file():
            return str(configured)
        found = shutil.which(binary_path)
        if found:
            return found
        raise ValueError(f"DWG sidecar not found: {binary_path}")

    @property
    def extractor_version(self) -> int:
        return DWG_EXTRACTOR_VERSION

    @property
    def binary_path(self) -> str:
        return self._binary_path

    def extract(self, path: str, *, limits: DwgLimits) -> DwgArtifact:
        source = Path(path)
        if not source.is_file():
            raise DwgExtractorError(f"DWG not found: {path}")
        command = [
            self._binary_path,
            "--input",
            str(source),
            "--max-entities",
            str(limits.max_entities),
            "--max-file-bytes",
            str(limits.max_file_bytes),
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=limits.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DwgExtractorError(
                f"DWG sidecar timed out after {limits.timeout_seconds}s"
            ) from exc
        except OSError as exc:
            raise DwgExtractorError(f"DWG sidecar cannot start: {exc}") from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()[-500:]
            raise DwgExtractorError(
                f"DWG sidecar exited {completed.returncode}: {detail}"
            )
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise DwgExtractorError("DWG sidecar returned invalid JSON") from exc
        try:
            artifact = artifact_from_payload(payload)
        except DwgContractError as exc:
            raise DwgExtractorError(f"DWG sidecar returned invalid artifact: {exc}") from exc
        return artifact
