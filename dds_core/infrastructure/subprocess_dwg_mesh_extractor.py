"""Subprocess adapter for the optional shaded 3D mesh export."""

from __future__ import annotations

from pathlib import Path

from ..domain.dwg import DwgExtractorError, DwgLimits
from ..domain.dwg_artifacts import DwgMeshArtifact, validate_mesh_payload
from .sidecar_runner import SidecarRunner


class SubprocessDwgMeshExtractor:
    """Run ``dds-dwg-extract --mesh`` and return the compact mesh payload."""

    def __init__(self, binary_path: str) -> None:
        self._runner = SidecarRunner(binary_path)

    @property
    def binary_path(self) -> str:
        return self._runner.binary_path

    def extract(
        self, path: str, *, limits: DwgLimits, max_triangles: int | None = None
    ) -> DwgMeshArtifact:
        source = Path(path)
        if not source.is_file():
            raise DwgExtractorError(f"DWG not found: {path}")
        if source.stat().st_size > limits.max_file_bytes:
            raise DwgExtractorError("DWG exceeds viewer size limit")
        requested = max_triangles if max_triangles is not None else limits.max_entities * 4
        max_triangles = max(1, min(1_000_000, requested))
        payload = self._runner.run_json_file(
            [
                "--mesh",
                "--input",
                path,
                "--max-triangles",
                str(max_triangles),
                "--max-file-bytes",
                str(limits.max_file_bytes),
            ],
            timeout=limits.timeout_seconds,
            label="mesh",
        )
        try:
            return validate_mesh_payload(payload)
        except ValueError as exc:
            raise DwgExtractorError(f"DWG mesh sidecar returned an unsupported payload: {exc}") from exc
