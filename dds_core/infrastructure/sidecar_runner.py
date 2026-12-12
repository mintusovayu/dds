"""Shared process runner for the DWG Rust sidecar."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ..domain.dwg import DwgExtractorError


class SidecarRunner:
    """Resolve the sidecar binary and run it with a uniform error contract."""

    def __init__(self, binary_path: str) -> None:
        configured = Path(binary_path).expanduser()
        self._binary_path = str(configured) if configured.is_file() else ""
        if not self._binary_path:
            found = shutil.which(binary_path)
            if not found:
                raise ValueError(f"DWG sidecar not found: {binary_path}")
            self._binary_path = found

    @property
    def binary_path(self) -> str:
        return self._binary_path

    def run(self, args: list[str], *, timeout: int, label: str) -> subprocess.CompletedProcess[str]:
        try:
            completed = subprocess.run(
                [self._binary_path, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise DwgExtractorError(f"{label} timed out") from exc
        except OSError as exc:
            raise DwgExtractorError(f"{label} sidecar cannot start: {exc}") from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()[-500:]
            raise DwgExtractorError(f"{label} sidecar exited {completed.returncode}: {detail}")
        return completed

    def run_json_file(self, args: list[str], *, timeout: int, label: str) -> dict[str, Any]:
        fd, temporary = tempfile.mkstemp(prefix=f".dwg-{label}-", suffix=".json")
        os.close(fd)
        try:
            self.run([*args, "--output", temporary], timeout=timeout, label=label)
            if Path(temporary).stat().st_size > 512 * 1024 * 1024:
                raise DwgExtractorError(f"{label} sidecar payload exceeds 512 MiB")
            with open(temporary, encoding="utf-8") as stream:
                payload = json.load(stream)
            if not isinstance(payload, dict):
                raise DwgExtractorError(f"{label} sidecar payload is not an object")
            return payload
        except (OSError, json.JSONDecodeError) as exc:
            raise DwgExtractorError(f"{label} sidecar returned invalid JSON: {exc}") from exc
        finally:
            try:
                os.unlink(temporary)
            except OSError:
                pass

    def run_json_stdout(self, args: list[str], *, timeout: int, label: str) -> dict[str, Any]:
        completed = self.run(args, timeout=timeout, label=label)
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise DwgExtractorError(f"{label} sidecar returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise DwgExtractorError(f"{label} sidecar payload is not an object")
        return payload
