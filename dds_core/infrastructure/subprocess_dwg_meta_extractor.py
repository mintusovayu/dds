"""Subprocess adapter for lightweight DWG layout/layer metadata."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ..domain.dwg import DwgExtractorError, DwgLimits
from ..domain.dwg_artifacts import validate_meta_payload


class SubprocessDwgMetaExtractor:
    def __init__(self, binary_path: str) -> None:
        candidate = Path(binary_path).expanduser()
        self._binary_path = str(candidate) if candidate.is_file() else ""
        if not self._binary_path:
            found = shutil.which(binary_path)
            if not found:
                raise ValueError(f"DWG sidecar not found: {binary_path}")
            self._binary_path = found
        self._cache: dict[tuple[str, int, int], dict[str, Any]] = {}

    @property
    def binary_path(self) -> str:
        return self._binary_path

    def extract(self, path: str, *, limits: DwgLimits) -> dict[str, Any]:
        source = Path(path)
        if not source.is_file():
            raise DwgExtractorError(f"DWG not found: {path}")
        stat = source.stat()
        if stat.st_size > limits.max_file_bytes:
            raise DwgExtractorError("DWG exceeds viewer size limit")
        key = (str(source), stat.st_mtime_ns, stat.st_size)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        fd, temporary = tempfile.mkstemp(prefix=".dwg-meta-", suffix=".json")
        os.close(fd)
        command = [
            self._binary_path,
            "--meta",
            "--input",
            path,
            "--output",
            temporary,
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
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout or "").strip()[-500:]
                raise DwgExtractorError(
                    f"DWG meta sidecar exited {completed.returncode}: {detail}"
                )
            with open(temporary, encoding="utf-8") as stream:
                payload = json.load(stream)
        except subprocess.TimeoutExpired as exc:
            raise DwgExtractorError("DWG meta extraction timed out") from exc
        except OSError as exc:
            raise DwgExtractorError(f"DWG meta sidecar cannot start: {exc}") from exc
        finally:
            try:
                os.unlink(temporary)
            except OSError:
                pass
        try:
            validated = validate_meta_payload(payload)
        except ValueError as exc:
            raise DwgExtractorError(
                f"DWG meta sidecar returned an unsupported payload: {exc}"
            ) from exc
        if len(self._cache) > 32:
            self._cache.clear()
        self._cache[key] = validated
        return validated
