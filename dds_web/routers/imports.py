"""Import routes: file-name export, RB_DocCard and TQR registry."""

from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..api_errors import ApiError
from ..auth import AdminSessionDep
from ..config_io import read_config_file, write_config_file
from ..context import SystemDepsDep
from ..schemas.system import (
    FileNamesExportInfoResponse,
    FileNamesExportResponse,
    RbDocCardApplyResponse,
    RbDocCardPreviewResponse,
    TqrRegistryUploadResponse,
)

router = APIRouter()


@router.get(
    "/system/file-names-export",
    response_model=FileNamesExportInfoResponse,
)
async def get_file_names_export_info(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> FileNamesExportInfoResponse:
    _ = session
    exporter = deps.file_names_exporter
    if exporter is None:
        raise ApiError(status_code=503, detail="Выгрузка имён недоступна.")
    path = exporter.default_path
    loop = asyncio.get_running_loop()
    count = await loop.run_in_executor(deps.api_executor, exporter.count)
    return FileNamesExportInfoResponse(
        path=path,
        file_name=Path(path).name,
        document_count=count,
        exists=Path(path).is_file(),
    )


@router.get(
    "/system/file-names-export/download",
    response_class=FileResponse,
)
async def download_file_names_export(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> FileResponse:
    """Скачивает уже созданный файл выгрузки на клиентский компьютер."""
    _ = session
    exporter = deps.file_names_exporter
    if exporter is None:
        raise ApiError(status_code=503, detail="Выгрузка имён недоступна.")
    path = Path(exporter.default_path)
    if not path.is_file():
        raise ApiError(
            status_code=404,
            detail="Файл выгрузки ещё не создан. Сначала выполните выгрузку.",
        )
    return FileResponse(
        path=str(path),
        media_type="application/octet-stream",
        filename=path.name,
    )


@router.post(
    "/system/file-names-export",
    response_model=FileNamesExportResponse,
)
async def export_file_names(
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> FileNamesExportResponse:
    _ = session
    exporter = deps.file_names_exporter
    if exporter is None:
        raise ApiError(status_code=503, detail="Выгрузка имён недоступна.")
    loop = asyncio.get_running_loop()
    try:
        path, count = await loop.run_in_executor(deps.api_executor, exporter.export)
    except RuntimeError as exc:
        raise ApiError(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise ApiError(status_code=500, detail=f"Ошибка выгрузки имён: {exc}") from exc
    return FileNamesExportResponse(
        path=path,
        file_name=Path(path).name,
        document_count=count,
        message=f"Выгружено документов: {count}",
    )


def _save_rb_upload(file: UploadFile) -> Path:
    if not (file.filename or "").lower().endswith(".xlsx"):
        raise ApiError(status_code=400, detail="Ожидается файл .xlsx.")
    fd, temp_name = tempfile.mkstemp(prefix="rb-doc-card-", suffix=".xlsx")
    os.close(fd)
    path = Path(temp_name)
    total = 0
    try:
        with path.open("wb") as stream:
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 64 * 1024 * 1024:
                    raise ApiError(status_code=413, detail="Файл слишком большой.")
                stream.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


@router.post(
    "/system/rb-doc-card/preview",
    response_model=RbDocCardPreviewResponse,
)
async def preview_rb_doc_card(
    file: UploadFile = File(...),
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> RbDocCardPreviewResponse:
    """Сопоставляет RB_DocCard с документами без записи изменений."""
    _ = session
    importer = deps.rb_doc_card_importer
    if importer is None:
        raise ApiError(status_code=503, detail="Импорт RB_DocCard недоступен.")
    loop = asyncio.get_running_loop()
    path = await loop.run_in_executor(deps.api_executor, _save_rb_upload, file)
    try:
        result = await loop.run_in_executor(deps.api_executor, importer.preview, path)
    finally:
        path.unlink(missing_ok=True)
    return RbDocCardPreviewResponse.model_validate(result)


@router.post(
    "/system/rb-doc-card/apply",
    response_model=RbDocCardApplyResponse,
)
async def apply_rb_doc_card(
    file: UploadFile = File(...),
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> RbDocCardApplyResponse:
    """Применяет RB_DocCard к WBS, дисциплине, DocTitle и ObjectCode."""
    _ = session
    importer = deps.rb_doc_card_importer
    if importer is None:
        raise ApiError(status_code=503, detail="Импорт RB_DocCard недоступен.")
    loop = asyncio.get_running_loop()
    path = await loop.run_in_executor(deps.api_executor, _save_rb_upload, file)
    try:
        result = await loop.run_in_executor(deps.api_executor, importer.apply, path)
    finally:
        path.unlink(missing_ok=True)
    deps.search_engine.invalidate_search_cache()
    return RbDocCardApplyResponse.model_validate(result)


@router.post("/system/tqr-registry/upload", response_model=TqrRegistryUploadResponse)
async def upload_tqr_registry(
    file: UploadFile = File(...),
    *,
    deps: SystemDepsDep,
    session: AdminSessionDep,
) -> dict[str, object]:
    """Загружает XLSX-реестр TQR с компьютера пользователя в docs/."""
    _ = session
    original_name = Path(file.filename or "").name
    if not original_name or not original_name.lower().endswith(".xlsx"):
        raise ApiError(status_code=400, detail="Требуется файл .xlsx.")
    docs_dir = Path(deps.config_path).resolve().parent / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    target = docs_dir / original_name
    temp = docs_dir / f".{original_name}.upload.tmp"
    max_size = 100 * 1024 * 1024
    total = 0
    try:
        with temp.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_size:
                    raise ApiError(status_code=413, detail="Файл больше 100 МБ.")
                out.write(chunk)
        os.replace(temp, target)
    except HTTPException:
        temp.unlink(missing_ok=True)
        raise
    except OSError as exc:
        temp.unlink(missing_ok=True)
        raise ApiError(status_code=500, detail=f"Ошибка сохранения файла: {exc}") from exc

    config = await asyncio.get_running_loop().run_in_executor(
        deps.api_executor,
        read_config_file,
        deps.config_path,
    )
    if not config:
        raise ApiError(status_code=500, detail="Файл конфигурации повреждён.")
    config.setdefault("dds", {})["tqr_registry_path"] = str(target.relative_to(docs_dir.parent))
    await asyncio.get_running_loop().run_in_executor(
        deps.api_executor,
        write_config_file,
        deps.config_path,
        config,
    )

    importer = deps.tqr_registry_importer
    if importer is None:
        raise ApiError(status_code=503, detail="Импорт реестра недоступен.")
    try:
        imported = await asyncio.get_running_loop().run_in_executor(
            deps.scan_executor or deps.api_executor,
            importer,
            target,
        )
    except Exception as exc:
        raise ApiError(
            status_code=500,
            detail=f"Файл сохранён, но импорт не удался: {exc}",
        ) from exc
    return {
        "path": str(target.relative_to(docs_dir.parent)),
        "file_name": target.name,
        "imported": imported,
        "message": f"Реестр загружен и импортирован: {imported} строк.",
    }
