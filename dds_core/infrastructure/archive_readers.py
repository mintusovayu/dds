"""Bounded archive reader adapters (zip/7z/rar)."""

from __future__ import annotations

import shutil
import subprocess
import threading
import zipfile
from pathlib import Path
from typing import Protocol

from .archive_models import ArchiveEntry, kind
from .archive_policy import (
    CHUNK as _CHUNK,
)
from .archive_policy import (
    MAX_DWG as _MAX_DWG,
)
from .archive_policy import (
    MAX_ENTRIES as _MAX_ENTRIES,
)
from .archive_policy import (
    MAX_LIST_BYTES as _MAX_LIST_BYTES,
)
from .archive_policy import (
    MAX_RATIO as _MAX_RATIO,
)
from .archive_policy import (
    MAX_UNCOMPRESSED as _MAX_UNCOMPRESSED,
)
from .archive_policy import (
    ArchiveError,
)
from .archive_policy import (
    safe_name as _safe_name,
)


class ArchiveReader(Protocol):
    suffixes: frozenset[str]

    def entries(self, archive: Path) -> list[ArchiveEntry]: ...

    def extract(self, archive: Path, entry_path: str, temporary: Path) -> None: ...


def _bounded_command(command: list[str], *, timeout: float, max_output: int) -> bytes:
    proc = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    chunks: list[bytes] = []
    total = 0
    try:
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > max_output:
                proc.kill()
                raise ArchiveError("archive listing is too large")
            chunks.append(chunk)
        try:
            returncode = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            raise ArchiveError("archive tool timed out") from exc
        if returncode not in (0, 1):
            raise ArchiveError("archive cannot be opened")
        return b"".join(chunks)
    finally:
        timer.cancel()
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.poll() is None:
            proc.kill()


class ZipArchiveReader:
    suffixes = frozenset({".zip"})

    def entries(self, archive: Path) -> list[ArchiveEntry]:
        try:
            with zipfile.ZipFile(archive) as source:
                infos = source.infolist()
        except (OSError, zipfile.BadZipFile) as exc:
            raise ArchiveError("archive cannot be opened") from exc
        if len(infos) > _MAX_ENTRIES:
            raise ArchiveError("archive has too many entries")
        total = 0
        compressed_total = 0
        result: list[ArchiveEntry] = []
        for info in infos:
            if info.is_dir():
                continue
            if info.flag_bits & 0x1:
                raise ArchiveError("encrypted archive is not supported")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ArchiveError("archive contains a symlink")
            name = _safe_name(info.filename)
            size = max(0, int(info.file_size))
            compressed = max(0, int(info.compress_size))
            if size > _MAX_DWG:
                raise ArchiveError("archive entry is too large")
            if size and size > max(1, compressed) * _MAX_RATIO:
                raise ArchiveError("archive compression ratio is too large")
            total += size
            compressed_total += compressed
            if total > _MAX_UNCOMPRESSED:
                raise ArchiveError("archive is too large")
            result.append(ArchiveEntry(name, size, kind(name)))
        if compressed_total and total > compressed_total * _MAX_RATIO:
            raise ArchiveError("archive compression ratio is too large")
        return result

    def extract(self, archive: Path, entry_path: str, temporary: Path) -> None:
        try:
            with zipfile.ZipFile(archive) as source:
                info = source.getinfo(entry_path)
                if info.flag_bits & 0x1:
                    raise ArchiveError("encrypted archive is not supported")
                if info.file_size > _MAX_DWG:
                    raise ArchiveError("archive entry is too large")
                with source.open(info, "r") as stream, temporary.open("wb") as target:
                    total = 0
                    while True:
                        chunk = stream.read(_CHUNK)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > _MAX_DWG:
                            raise ArchiveError("archive entry is too large")
                        target.write(chunk)
        except KeyError as exc:
            raise ArchiveError("archive entry not found") from exc
        except ArchiveError:
            raise
        except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
            raise ArchiveError("archive cannot be read") from exc


class ExternalArchiveReader:
    def __init__(self, tool: str, suffix: str) -> None:
        self.tool = tool
        self.suffixes = frozenset({suffix})

    def _text(self, archive: Path) -> str:
        executable = shutil.which(self.tool)
        if executable is None:
            raise ArchiveError(f"{self.tool} extraction is not installed")
        command = (
            [executable, "l", "-slt", "-ba", "--", str(archive)]
            if self.tool == "7z"
            else [executable, "lb", str(archive)]
        )
        data = _bounded_command(command, timeout=30, max_output=_MAX_LIST_BYTES)
        return data.decode("utf-8", errors="replace")

    def entries(self, archive: Path) -> list[ArchiveEntry]:
        text = self._text(archive)
        result: list[ArchiveEntry] = []
        if self.tool == "7z":
            current: dict[str, str] = {}
            for line in [*text.splitlines(), ""]:
                if not line.strip():
                    name = current.get("Path")
                    if name and "D" not in current.get("Attributes", ""):
                        safe = _safe_name(name)
                        size = int(current.get("Size", "0") or 0)
                        if size > _MAX_DWG:
                            raise ArchiveError("archive entry is too large")
                        result.append(ArchiveEntry(safe, size, kind(safe)))
                    current = {}
                elif " = " in line:
                    key, value = line.split(" = ", 1)
                    current[key] = value
        else:
            for line in text.splitlines():
                name = line.strip()
                if name:
                    result.append(ArchiveEntry(_safe_name(name), 0, kind(name)))
        if len(result) > _MAX_ENTRIES:
            raise ArchiveError("archive has too many entries")
        if sum(entry.size for entry in result) > _MAX_UNCOMPRESSED:
            raise ArchiveError("archive is too large")
        return result

    def extract(self, archive: Path, entry_path: str, temporary: Path) -> None:
        executable = shutil.which(self.tool)
        if executable is None:
            raise ArchiveError("archive extractor is not installed")
        command = (
            [executable, "x", "-so", "--", str(archive), entry_path]
            if self.tool == "7z"
            else [executable, "p", "-inul", str(archive), entry_path]
        )
        proc = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
        timer = threading.Timer(60, proc.kill)
        timer.start()
        total = 0
        try:
            assert proc.stdout is not None
            with temporary.open("wb") as target:
                while True:
                    chunk = proc.stdout.read(_CHUNK)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > _MAX_DWG:
                        proc.kill()
                        raise ArchiveError("archive entry is too large")
                    target.write(chunk)
            try:
                returncode = proc.wait(timeout=60)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                raise ArchiveError("archive extraction timed out") from exc
            if returncode != 0:
                raise ArchiveError("archive entry cannot be extracted")
        finally:
            timer.cancel()
            if proc.stdout is not None:
                proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
