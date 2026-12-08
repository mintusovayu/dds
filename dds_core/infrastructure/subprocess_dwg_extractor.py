"""Subprocess adapter for the Rust ``dds-dwg-extract`` sidecar."""

from __future__ import annotations

from pathlib import Path

from ..domain.dwg import (
    DWG_EXTRACTOR_VERSION,
    DwgArtifact,
    DwgContractError,
    DwgExtractorError,
    DwgLimits,
)
from .dwg_artifact_codec import artifact_from_payload
from .sidecar_runner import SidecarRunner


class SubprocessDwgExtractor:
    """Run one untrusted DWG through an isolated process."""

    def __init__(self, binary_path: str) -> None:
        self._runner = SidecarRunner(binary_path)

    @property
    def extractor_version(self) -> int:
        return DWG_EXTRACTOR_VERSION

    @property
    def binary_path(self) -> str:
        return self._runner.binary_path

    def extract(self, path: str, *, limits: DwgLimits) -> DwgArtifact:
        source = Path(path)
        if not source.is_file():
            raise DwgExtractorError(f"DWG not found: {path}")
        payload = self._runner.run_json_stdout(
            [
                "--input",
                str(source),
                "--max-entities",
                str(limits.max_entities),
                "--max-file-bytes",
                str(limits.max_file_bytes),
            ],
            timeout=limits.timeout_seconds,
            label="artifact",
        )
        try:
            artifact = artifact_from_payload(payload)
        except DwgContractError as exc:
            raise DwgExtractorError(f"DWG sidecar returned invalid artifact: {exc}") from exc
        return artifact
