"""Log file listing, download and archive routes."""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from ..api_errors import ApiError
from ..auth import AdminSessionDep
from ..bootstrap.config_contract import resolve_path_value
from ..config_io import read_config_file
from ..context import SystemDepsDep
from ..schemas.system import LogFileInfo, LogsResponse

router = APIRouter()


_MAX_LOG_ARCHIVE_BYTES = 512 * 1024 * 1024
_WINDOWS_PATH = re.compile(r"(?i)\b[A-Z]:\\[^\s\"<>|]+")
_UNC_PATH = re.compile(r"(?i)\\\\[^\s\"<>|]+")
_REDACTED_SUFFIXES = {".log", ".jsonl", ".txt"}


def _redact_log_text(text: str) -> str:
    """Убирает абсолютные Windows-пути из экспортируемого лога."""
    return _UNC_PATH.sub("<path>", _WINDOWS_PATH.sub("<path>", text))


async def _log_directory(deps: SystemDepsDep) -> Path:
    """Возвращает разрешённый каталог логов из config.json."""
    loop = asyncio.get_running_loop()
    config = await loop.run_in_executor(deps.api_executor, read_config_file, deps.config_path)
    dds_config = config.get("dds", {}) if isinstance(config, dict) else {}
    value = str(dds_config.get("log_directory") or "dds_logs")
    return Path(resolve_path_value(value, deps.config_path)).resolve()


def _log_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(
        (path for path in directory.iterdir() if path.is_file() and not path.is_symlink()),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )


def _safe_log_path(directory: Path, name: str) -> Path:
    if not name or name in {".", ".."} or "/" in name or "\\" in name:
        raise ApiError(status_code=400, detail="Недопустимое имя лога.")
    candidate = directory / name
    try:
        if candidate.is_symlink():
            raise ApiError(status_code=404, detail="Лог не найден.")
        resolved = candidate.resolve(strict=True)
        if resolved.parent != directory:
            raise ApiError(status_code=400, detail="Недопустимый путь лога.")
        if not resolved.is_file():
            raise ApiError(status_code=404, detail="Лог не найден.")
    except HTTPException:
        raise
    except (OSError, RuntimeError):
        raise ApiError(status_code=404, detail="Лог не найден.") from None
    return resolved


def _log_info(path: Path) -> LogFileInfo:
    stat = path.stat()
    return LogFileInfo(
        name=path.name,
        size_bytes=stat.st_size,
        mtime_utc=datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
        download_url="/api/system/logs/download?name=" + quote(path.name, safe=""),
    )


@router.get("/system/logs", response_model=LogsResponse)
async def list_logs(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> LogsResponse:
    """Список файлов в каталоге логов (только администратор)."""
    _ = session
    directory = await _log_directory(deps)
    files = _log_files(directory)
    return LogsResponse(
        log_directory=str(directory),
        files=[_log_info(path) for path in files],
        total_bytes=sum(path.stat().st_size for path in files),
    )


@router.get("/system/logs/download", response_class=FileResponse)
async def download_log(
    name: str = Query(..., min_length=1, max_length=255),
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> FileResponse:
    """Скачивает один файл лога; путь ограничен каталогом логов."""
    _ = session
    directory = await _log_directory(deps)
    path = _safe_log_path(directory, name)
    media_type = (
        "text/plain; charset=utf-8"
        if path.suffix.lower() in {".log", ".txt", ".jsonl"}
        else "application/octet-stream"
    )
    return FileResponse(path=str(path), media_type=media_type, filename=path.name)


@router.get("/system/logs/archive", response_class=FileResponse)
async def download_logs_archive(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> FileResponse:
    """Скачивает все логи одним ZIP; размер ограничен."""
    _ = session
    directory = await _log_directory(deps)
    files = _log_files(directory)
    if not files:
        raise ApiError(status_code=404, detail="Файлы логов не найдены.")
    total = sum(path.stat().st_size for path in files)
    if total > _MAX_LOG_ARCHIVE_BYTES:
        raise ApiError(
            status_code=413,
            detail="Архив логов слишком большой; скачивайте файлы по отдельности.",
        )
    fd, temp_name = tempfile.mkstemp(prefix="dds-logs-", suffix=".zip")
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with zipfile.ZipFile(temp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                if path.suffix.lower() not in _REDACTED_SUFFIXES:
                    archive.write(path, arcname=path.name)
                    continue
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    archive.write(path, arcname=path.name)
                    continue
                archive.writestr(path.name, _redact_log_text(text))
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
    return FileResponse(
        path=str(temp_path),
        media_type="application/zip",
        filename="dds_logs.zip",
        background=BackgroundTask(temp_path.unlink, missing_ok=True),
    )
