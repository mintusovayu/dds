"""Subprocess adapter for the optional shaded 3D mesh export."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ..domain.dwg import DwgExtractorError, DwgLimits
from ..domain.dwg_artifacts import validate_mesh_payload


class SubprocessDwgMeshExtractor:
    """Run ``dds-dwg-extract --mesh`` and return the compact mesh payload."""

    def __init__(self, binary_path: str) -> None:
        candidate = Path(binary_path).expanduser()
        self._binary_path = str(candidate) if candidate.is_file() else ""
        if not self._binary_path:
            found = shutil.which(binary_path)
            if not found:
                raise ValueError(f"DWG sidecar not found: {binary_path}")
            self._binary_path = found

    @property
    def binary_path(self) -> str:
        return self._binary_path

    def extract(
        self, path: str, *, limits: DwgLimits, max_triangles: int | None = None
    ) -> dict[str, Any]:
        source = Path(path)
        if not source.is_file():
            raise DwgExtractorError(f"DWG not found: {path}")
        if source.stat().st_size > limits.max_file_bytes:
            raise DwgExtractorError("DWG exceeds viewer size limit")
        requested = max_triangles if max_triangles is not None else limits.max_entities * 4
        max_triangles = max(1, min(1_000_000, requested))
        fd, temporary = tempfile.mkstemp(prefix=".dwg-mesh-", suffix=".json")
        os.close(fd)
        command = [
            self._binary_path,
            "--mesh",
            "--input",
            path,
            "--max-triangles",
            str(max_triangles),
            "--output",
            temporary,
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
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout or "").strip()[-500:]
                raise DwgExtractorError(
                    f"DWG mesh sidecar exited {completed.returncode}: {detail}"
                )
            try:
                with open(temporary, encoding="utf-8") as stream:
                    payload = json.load(stream)
            except (OSError, json.JSONDecodeError) as exc:
                raise DwgExtractorError(
                    f"DWG mesh sidecar returned invalid JSON: {exc}"
                ) from exc
        except subprocess.TimeoutExpired as exc:
            raise DwgExtractorError("DWG mesh extraction timed out") from exc
        except OSError as exc:
            raise DwgExtractorError(f"DWG mesh sidecar cannot start: {exc}") from exc
        finally:
            try:
                os.unlink(temporary)
            except OSError:
                pass
        try:
            return validate_mesh_payload(payload)
        except ValueError as exc:
            raise DwgExtractorError(f"DWG mesh sidecar returned an unsupported payload: {exc}") from exc
