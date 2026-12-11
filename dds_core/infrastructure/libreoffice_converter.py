"""LibreOffice headless converter for Office documents.

The converter is a thin, isolated subprocess adapter.  It deliberately does
not use UNO: the DDS web process must not depend on LibreOffice's Python ABI
or share its mutable state.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import signal
from pathlib import Path

_CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_WRITER_SUFFIXES = {".doc", ".docx"}
_CALC_SUFFIXES = {".xls", ".xlsx", ".xlsm"}
SUPPORTED_SUFFIXES = _WRITER_SUFFIXES | _CALC_SUFFIXES


class LibreOfficeError(RuntimeError):
    """Base class for LibreOffice conversion failures."""


class LibreOfficeUnavailableError(LibreOfficeError):
    """The configured LibreOffice binary is missing or not executable."""


class LibreOfficeTimeoutError(LibreOfficeError):
    """The conversion exceeded its deadline."""


class LibreOfficeConversionError(LibreOfficeError):
    """The process finished without a valid PDF."""


def _pdf_filter(suffix: str) -> str:
    if suffix.lower() in _WRITER_SUFFIXES:
        return "pdf:writer_pdf_Export"
    if suffix.lower() in _CALC_SUFFIXES:
        return "pdf:calc_pdf_Export"
    raise LibreOfficeConversionError(f"unsupported Office extension: {suffix}")


class LibreOfficeConverter:
    """Run ``soffice --headless --convert-to`` in an isolated profile."""

    def __init__(
        self,
        binary: str | Path,
        *,
        profile_root: str | Path | None = None,
        version: str = "",
        command_timeout: float = 180.0,
    ) -> None:
        self.binary = Path(binary)
        self.profile_root = Path(profile_root) if profile_root else None
        self._version = version.strip()
        self.command_timeout = max(1.0, float(command_timeout))

    def supports(self, suffix: str) -> bool:
        return suffix.lower() in SUPPORTED_SUFFIXES

    def build_command(self, source: Path, outdir: Path, profile: Path) -> list[str]:
        """Build the exact argument vector; exposed for unit tests."""
        if not self.supports(source.suffix):
            raise LibreOfficeConversionError(f"unsupported Office extension: {source.suffix}")
        return [
            str(self.binary),
            f"-env:UserInstallation={profile.as_uri()}",
            "--headless",
            "--norestore",
            "--nolockcheck",
            "--nodefault",
            "--nofirststartwizard",
            "--convert-to",
            _pdf_filter(source.suffix),
            "--outdir",
            str(outdir),
            str(source),
        ]

    async def version(self) -> str:
        """Return a short LibreOffice version string for cache keys."""
        if self._version:
            return self._version
        if not self.binary.exists():
            return "unavailable"
        try:
            proc = await _start_process(
                [str(self.binary), "--version"],
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, _ = await asyncio.wait_for(proc.communicate(), 5.0)
            except TimeoutError:
                await _kill_tree(proc)
                return "unknown"
            if proc.returncode != 0:
                return "unknown"
            text = stdout.decode(errors="replace").strip().splitlines()
            detected = text[0][:120] if text else "unknown"
            self._version = detected
            return detected
        except (OSError, RuntimeError):
            return "unknown"

    async def convert(
        self,
        source: Path,
        workdir: Path,
        *,
        timeout: float | None = None,
    ) -> Path:
        """Convert one Office file to PDF and return the output path."""
        if not self.binary.exists():
            raise LibreOfficeUnavailableError(f"LibreOffice binary not found: {self.binary}")
        if not source.is_file():
            raise LibreOfficeConversionError(f"source file not found: {source}")
        if not self.supports(source.suffix):
            raise LibreOfficeConversionError(f"unsupported Office extension: {source.suffix}")

        outdir = workdir / "out"
        profile = workdir / "profile"
        outdir.mkdir(parents=True, exist_ok=True)
        profile.mkdir(parents=True, exist_ok=True)
        command = self.build_command(source, outdir, profile)
        proc = await _start_process(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        deadline = max(1.0, float(timeout if timeout is not None else self.command_timeout))
        try:
            await asyncio.wait_for(proc.communicate(), deadline)
        except TimeoutError:
            await _kill_tree(proc)
            raise LibreOfficeTimeoutError(
                f"LibreOffice conversion timed out after {deadline:.0f}s"
            ) from None
        except Exception:
            await _kill_tree(proc)
            raise

        if proc.returncode != 0:
            _, stderr = await proc.communicate()
            detail = stderr.decode(errors="replace").strip()[-400:]
            raise LibreOfficeConversionError(
                f"LibreOffice exited with {proc.returncode}: {detail or 'no stderr'}"
            )

        expected = outdir / f"{source.stem}.pdf"
        candidates = [expected] if expected.is_file() else sorted(outdir.glob("*.pdf"))
        if not candidates:
            raise LibreOfficeConversionError("LibreOffice did not produce a PDF")
        result = candidates[0]
        try:
            with result.open("rb") as stream:
                magic = stream.read(5)
        except OSError as exc:
            raise LibreOfficeConversionError("cannot read LibreOffice output") from exc
        if magic != b"%PDF-" or result.stat().st_size < 64:
            raise LibreOfficeConversionError("LibreOffice output is not a valid PDF")
        return result


async def _start_process(
    command: list[str],
    *,
    stdout: int | None = None,
    stderr: int | None = None,
) -> asyncio.subprocess.Process:
    if os.name == "nt":
        return await asyncio.create_subprocess_exec(
            *command,
            stdout=stdout,
            stderr=stderr,
            creationflags=_CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP,
        )
    return await asyncio.create_subprocess_exec(
        *command,
        stdout=stdout,
        stderr=stderr,
        start_new_session=True,
    )


async def _kill_tree(proc: asyncio.subprocess.Process) -> None:
    """Kill the LibreOffice process tree and reap the launcher."""
    if os.name == "nt":
        try:
            killer = await asyncio.create_subprocess_exec(
                "taskkill",
                "/PID",
                str(proc.pid),
                "/T",
                "/F",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                creationflags=_CREATE_NO_WINDOW,
            )
            await asyncio.wait_for(killer.wait(), 10.0)
        except (OSError, TimeoutError, RuntimeError):
            pass
        try:
            proc.kill()
        except ProcessLookupError:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except ProcessLookupError:
                pass
    try:
        await asyncio.wait_for(proc.wait(), 5.0)
    except TimeoutError:
        pass


def find_libreoffice_binary(explicit: str | Path | None = None) -> Path | None:
    """Resolve a configured binary or discover the platform default."""
    if explicit:
        path = Path(explicit)
        return path if path.is_file() else None
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return Path(found)
    if os.name == "nt":
        for candidate in (
            Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
            Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
        ):
            if candidate.is_file():
                return candidate
    return None


__all__ = [
    "SUPPORTED_SUFFIXES",
    "LibreOfficeConversionError",
    "LibreOfficeConverter",
    "LibreOfficeError",
    "LibreOfficeTimeoutError",
    "LibreOfficeUnavailableError",
    "find_libreoffice_binary",
]
