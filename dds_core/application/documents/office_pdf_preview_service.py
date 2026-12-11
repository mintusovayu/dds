"""PDF preview for Office files via an external LibreOffice converter."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from ...domain.office_preview import IOfficePdfConverter
from .office_preview_service import (
    MAX_FILE_BYTES,
    OfficePreviewError,
    _check_legacy_xls,
    _preflight_ooxml,
)

SUPPORTED_OFFICE_SUFFIXES = {".docx", ".doc", ".xlsx", ".xls", ".xlsm"}
_LEGACY_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_CACHE_KEY_RE = re.compile(r"[^A-Za-z0-9._-]+")
PIPELINE_VERSION = "office-pdf-v1"


class OfficePdfError(RuntimeError):
    """The file cannot be converted into a safe PDF preview."""


class OfficePdfUnavailableError(OfficePdfError):
    """No configured converter or converter binary is available."""


class OfficePdfTimeoutError(OfficePdfError):
    """The conversion exceeded the configured deadline."""


class OfficePdfQueueFullError(OfficePdfError):
    """The conversion queue is saturated."""


@dataclass(frozen=True)
class PreparedOfficePdf:
    """Validated PDF and metadata used by the web layer."""

    pdf_path: Path
    page_count: int
    cache_key: str
    lo_version: str
    filter_name: str
    source_suffix: str
    from_cache: bool


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_key(value: str) -> str:
    return _CACHE_KEY_RE.sub("-", value).strip("-")[:180] or "unknown"


def _pdf_filter(suffix: str) -> str:
    if suffix in {".doc", ".docx"}:
        return "writer_pdf_Export"
    if suffix in {".xls", ".xlsx", ".xlsm"}:
        return "calc_pdf_Export"
    raise OfficePdfError(f"Формат не поддерживается: {suffix}")


class OfficePdfPreviewService:
    """Convert DOC/DOCX/XLS/XLSX to a cached PDF and validate it.

    The service intentionally owns the filesystem cache and preflight checks;
    the converter only knows how to invoke LibreOffice.
    """

    def __init__(
        self,
        converter: IOfficePdfConverter,
        cache_dir: str | Path,
        *,
        temp_dir: str | Path | None = None,
        max_cache_bytes: int = 2 * 1024 * 1024 * 1024,
        max_pdf_bytes: int = 256 * 1024 * 1024,
        max_pages: int = 500,
        timeout: float = 180.0,
        concurrency: int = 1,
        queue_timeout: float = 5.0,
    ) -> None:
        self.converter = converter
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.temp_dir = Path(temp_dir) if temp_dir else self.cache_dir / "tmp"
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.max_cache_bytes = max(1, int(max_cache_bytes))
        self.max_pdf_bytes = max(1, int(max_pdf_bytes))
        self.max_pages = max(1, int(max_pages))
        self.timeout = max(1.0, float(timeout))
        self.queue_timeout = max(0.1, float(queue_timeout))
        self._slots = asyncio.Semaphore(max(1, int(concurrency)))
        self._locks: dict[str, asyncio.Lock] = {}
        self._version_cache: str | None = None
        self._stores_since_prune = 0

    @property
    def enabled(self) -> bool:
        return True

    async def status(self) -> dict[str, object]:
        """Return a non-sensitive readiness payload for health checks."""
        return {
            "available": True,
            "provider": "libreoffice",
            "version": await self._converter_version(),
            "formats": sorted(SUPPORTED_OFFICE_SUFFIXES),
            "max_pages": self.max_pages,
        }

    async def prepare(self, source: Path, *, timeout: float | None = None) -> PreparedOfficePdf:
        suffix = source.suffix.lower()
        if suffix not in SUPPORTED_OFFICE_SUFFIXES:
            raise OfficePdfError(f"Формат не поддерживается: {suffix or 'без расширения'}")
        try:
            if source.stat().st_size > MAX_FILE_BYTES:
                raise OfficePdfError("Файл слишком большой для предпросмотра.")
        except OSError as exc:
            raise OfficePdfError("Файл недоступен.") from exc
        if not source.is_file():
            raise OfficePdfError("Файл недоступен.")
        await asyncio.to_thread(self._preflight, source)

        digest = await asyncio.to_thread(_sha256, source)
        version = await self._converter_version()
        filter_name = _pdf_filter(suffix)
        key = _safe_key(f"{digest}-{version}-{filter_name}-{PIPELINE_VERSION}")
        cached = self._read_cached(key, suffix, version, filter_name)
        if cached is not None:
            return cached

        lock = self._locks.setdefault(key, asyncio.Lock())
        try:
            async with lock:
                cached = self._read_cached(key, suffix, version, filter_name)
                if cached is not None:
                    return cached
                try:
                    await asyncio.wait_for(self._slots.acquire(), self.queue_timeout)
                except TimeoutError as exc:
                    raise OfficePdfQueueFullError("Очередь конвертации перегружена.") from exc
                try:
                    workdir = Path(tempfile.mkdtemp(dir=self.temp_dir, prefix="dds-lo-"))
                    try:
                        input_path = workdir / f"input{suffix}"
                        await asyncio.to_thread(shutil.copy2, source, input_path)
                        try:
                            produced = await self.converter.convert(
                                input_path,
                                workdir,
                                timeout=timeout if timeout is not None else self.timeout,
                            )
                        except TimeoutError as exc:
                            raise OfficePdfTimeoutError(
                                "Конвертация LibreOffice не завершилась."
                            ) from exc
                        except OfficePdfError:
                            raise
                        except Exception as exc:
                            name = type(exc).__name__.lower()
                            if "timeout" in name:
                                raise OfficePdfTimeoutError(
                                    "Конвертация LibreOffice не завершилась."
                                ) from exc
                            if "unavailable" in name:
                                raise OfficePdfUnavailableError("LibreOffice недоступен.") from exc
                            raise OfficePdfError("LibreOffice не смог открыть документ.") from exc
                        page_count = await asyncio.to_thread(self._validate_pdf, produced)
                        await asyncio.to_thread(
                            self._store,
                            key,
                            produced,
                            page_count,
                            suffix,
                            version,
                            filter_name,
                        )
                        return PreparedOfficePdf(
                            pdf_path=self._pdf_path(key),
                            page_count=page_count,
                            cache_key=key,
                            lo_version=version,
                            filter_name=filter_name,
                            source_suffix=suffix,
                            from_cache=False,
                        )
                    finally:
                        shutil.rmtree(workdir, ignore_errors=True)
                finally:
                    self._slots.release()
        finally:
            if self._locks.get(key) is lock:
                self._locks.pop(key, None)

    def _preflight(self, source: Path) -> None:
        try:
            if source.suffix.lower() in {".docx", ".xlsx", ".xlsm"}:
                _preflight_ooxml(source)
            elif source.suffix.lower() == ".xls":
                _check_legacy_xls(source)
            elif source.suffix.lower() == ".doc":
                with source.open("rb") as stream:
                    if stream.read(8) != _LEGACY_MAGIC:
                        raise OfficePdfError("Файл не является корректным DOC-контейнером.")
        except OfficePreviewError as exc:
            raise OfficePdfError(str(exc)) from exc
        except OSError as exc:
            raise OfficePdfError("Файл недоступен.") from exc

    async def _converter_version(self) -> str:
        if self._version_cache is not None:
            return self._version_cache
        try:
            version = await self.converter.version()
        except Exception:
            version = "unknown"
        self._version_cache = _safe_key(version or "unknown")
        return self._version_cache

    def _pdf_path(self, key: str) -> Path:
        return self.cache_dir / key / "document.pdf"

    def _read_cached(
        self, key: str, suffix: str, version: str, filter_name: str
    ) -> PreparedOfficePdf | None:
        path = self._pdf_path(key)
        if not path.is_file():
            return None
        try:
            page_count = self._validate_pdf(path)
        except OfficePdfError:
            shutil.rmtree(path.parent, ignore_errors=True)
            return None
        return PreparedOfficePdf(
            pdf_path=path,
            page_count=page_count,
            cache_key=key,
            lo_version=version,
            filter_name=filter_name,
            source_suffix=suffix,
            from_cache=True,
        )

    def _validate_pdf(self, path: Path) -> int:
        try:
            if path.stat().st_size > self.max_pdf_bytes:
                raise OfficePdfError("PDF предпросмотра слишком большой.")
            with pymupdf.open(path) as document:
                if document.needs_pass:
                    raise OfficePdfError("PDF предпросмотра защищён паролем.")
                page_count = int(document.page_count)
        except OfficePdfError:
            raise
        except Exception as exc:
            raise OfficePdfError("LibreOffice создал некорректный PDF.") from exc
        if page_count <= 0:
            raise OfficePdfError("В документе нет страниц.")
        if page_count > self.max_pages:
            raise OfficePdfError(
                f"Документ слишком большой для предпросмотра: {page_count} страниц."
            )
        return page_count

    def _store(
        self, key: str, produced: Path, page_count: int, suffix: str, version: str, filter_name: str
    ) -> None:
        target_dir = self.cache_dir / key
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / "document.pdf"
        temp = target_dir / ".document.pdf.tmp"
        shutil.copyfile(produced, temp)
        os.replace(temp, target)
        metadata = {
            "page_count": page_count,
            "source_suffix": suffix,
            "lo_version": version,
            "filter": filter_name,
            "pipeline": PIPELINE_VERSION,
        }
        metadata_path = target_dir / "document.json"
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
        self._stores_since_prune += 1
        if self._stores_since_prune >= 8:
            self._stores_since_prune = 0
            self._prune()

    def _prune(self) -> None:
        entries: list[tuple[float, int, Path]] = []
        total = 0
        for entry in self.cache_dir.iterdir():
            if not entry.is_dir() or entry.name == "tmp":
                continue
            pdf = entry / "document.pdf"
            if not pdf.is_file():
                continue
            try:
                size = pdf.stat().st_size
                mtime = entry.stat().st_mtime
            except OSError:
                continue
            total += size
            entries.append((mtime, size, entry))
        if total <= self.max_cache_bytes:
            return
        for _, size, entry in sorted(entries):
            if total <= self.max_cache_bytes:
                break
            shutil.rmtree(entry, ignore_errors=True)
            total -= size


__all__ = [
    "SUPPORTED_OFFICE_SUFFIXES",
    "OfficePdfError",
    "OfficePdfPreviewService",
    "OfficePdfQueueFullError",
    "OfficePdfTimeoutError",
    "OfficePdfUnavailableError",
    "PreparedOfficePdf",
]
