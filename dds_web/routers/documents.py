"""Маршруты документов, предпросмотра и подсветки."""

from __future__ import annotations

import asyncio
import mimetypes
import os
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path

from dds_core.application.archive_service import ArchiveError, ArchiveService, is_archive
from dds_core.application.native_preview_service import NativePreviewError, NativePreviewService
from dds_core.application.timeout_guard import run_with_timeout
from dds_core.application.unix_render_client import render_via_unix_socket
from dds_core.domain import config as core_config
from dds_core.domain.events import CoordinateSystemAnomalyDetected
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from ..auth import AdminSessionDep
from ..context import DocumentDepsDep, require_event_bus
from ..documents import (
    build_or_get_word_index,
    resolve_document_file,
    resolve_editable_file,
    resolve_native_file,
    resolve_runtime_path,
)
from ..schemas.documents import (
    DocumentCardResponse,
    DocumentResponse,
    EditableArchiveTreeResponse,
    EditableFilesResponse,
    EditablePreviewResponse,
    HighlightBox,
    HighlightsRequest,
    HighlightsResponse,
    PageTextBatchRequest,
    PageTextBatchResponse,
    PageTextResponse,
)

router = APIRouter()


_SET_KEY_RE = re.compile(r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+){2}$")


def _stream_download(
    path: Path,
    filename: str,
    media_type: str,
) -> StreamingResponse:
    """Отдаёт файл целиком, намеренно игнорируя Range.

    Persepolis/некоторые download-менеджеры сначала запрашивают
    ``Range: bytes=0-30`` для определения типа файла. Если ответить
    ``206``, PDF-менеджер может сохранить только эти 31 байт.
    Для PDF поэтому отключаем Range и отдаём полный поток.
    """

    def iterator() -> Iterator[bytes]:
        with path.open("rb") as source:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                yield chunk

    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Content-Length": str(path.stat().st_size),
        "Accept-Ranges": "none",
    }
    return StreamingResponse(
        iterator(),
        media_type=media_type,
        headers=headers,
        background=BackgroundTask(lambda: path.unlink(missing_ok=True)),
    )


@router.get("/documents/sets/{set_key}/archive")
async def download_document_set_archive(
    set_key: str,
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Скачать ZIP с последними ревизиями документов комплекта."""
    if not _SET_KEY_RE.fullmatch(set_key):
        raise HTTPException(status_code=400, detail="Некорректный код комплекта.")
    service = getattr(deps, "document_set_export_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Экспорт комплекта недоступен.")
    loop = asyncio.get_running_loop()
    try:
        path, filename = await loop.run_in_executor(
            deps.preview_executor or deps.api_executor,
            service.build_zip,
            set_key,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        path,
        media_type="application/zip",
        filename=filename,
        background=BackgroundTask(lambda: path.unlink(missing_ok=True)),
    )


@router.get("/documents/sets/{set_key}/merged")
@router.get("/documents/sets/{set_key}/merged.pdf", include_in_schema=False)
async def download_document_set_pdf(
    set_key: str,
    *,
    deps: DocumentDepsDep,
) -> StreamingResponse:
    """Скачать единый PDF последних ревизий комплекта без TQR."""
    if not _SET_KEY_RE.fullmatch(set_key):
        raise HTTPException(status_code=400, detail="Некорректный код комплекта.")
    service = getattr(deps, "document_set_export_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Экспорт комплекта недоступен.")
    loop = asyncio.get_running_loop()
    try:
        path, filename = await loop.run_in_executor(
            deps.preview_executor or deps.api_executor,
            service.build_merged_pdf,
            set_key,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _stream_download(path, filename, "application/octet-stream")


@router.get("/documents/{doc_id}", response_model=DocumentResponse)
async def get_document(
    doc_id: str,
    *,
    deps: DocumentDepsDep,
) -> DocumentResponse:
    """Возвращает метаданные документа."""
    loop = asyncio.get_running_loop()
    doc = await loop.run_in_executor(
        deps.api_executor,
        deps.search_engine.get_document_info,
        doc_id,
    )
    if doc is None:
        raise HTTPException(
            status_code=404,
            detail=f"Документ не найден: {doc_id}",
        )
    return DocumentResponse(
        doc_id=doc.doc_id,
        file_path=doc.file_path,
        file_hash=doc.file_hash,
        file_size=doc.file_size,
        page_count=doc.page_count,
        indexed_at=doc.indexed_at,
        last_modified=doc.last_modified,
    )


@router.get("/documents/{doc_id}/card", response_model=DocumentCardResponse)
async def get_document_card(
    doc_id: str,
    *,
    deps: DocumentDepsDep,
) -> DocumentCardResponse:
    """Возвращает карточку состояния документа и его связи."""
    service = deps.document_relation_service
    if service is None:
        raise HTTPException(status_code=503, detail="Связи документов недоступны.")
    loop = asyncio.get_running_loop()
    card_executor = deps.preview_executor or deps.api_executor
    card = await loop.run_in_executor(card_executor, service.get_card, doc_id)
    if card is None:
        raise HTTPException(status_code=404, detail=f"Документ не найден: {doc_id}")
    return DocumentCardResponse.model_validate(card)


@router.get(
    "/documents/{doc_id}/pages/{page_number}",
    response_model=PageTextResponse,
)
async def get_page_text(
    doc_id: str,
    page_number: int,
    *,
    deps: DocumentDepsDep,
) -> PageTextResponse:
    """Возвращает текст страницы документа.

    Обёрнут в ``run_with_timeout`` с дескриптором
    ``document.page_load`` (шаг 4.1 плана v5.0). При срабатывании
    таймаута публикуется ``OperationTimedOut`` (WARNING), клиенту
    возвращается HTTP 504.

    Вызов ``search_engine.get_page_text`` передаёт ``doc.file_hash``
    как часть ключа LRU-кэша (шаг 3.2): это обеспечивает
    автоинвалидацию кэша при переиндексации файла.
    """
    event_bus = require_event_bus(deps)
    loop = asyncio.get_running_loop()
    doc = await loop.run_in_executor(
        deps.api_executor,
        deps.search_engine.get_document_info,
        doc_id,
    )
    if doc is None:
        raise HTTPException(
            status_code=404,
            detail=f"Документ не найден: {doc_id}",
        )
    if page_number < 0 or page_number >= doc.page_count:
        raise HTTPException(
            status_code=400,
            detail=f"Номер страницы вне диапазона: 0–{doc.page_count - 1}",
        )

    try:
        text = await run_with_timeout(
            loop.run_in_executor(
                deps.api_executor,
                deps.search_engine.get_page_text,
                doc_id,
                page_number,
                doc.file_hash,
            ),
            operation="document.page_load",
            event_bus=event_bus,
            context=f"{doc_id}:{page_number}",
            recovery_action="Загрузка текста страницы прервана.",
        )
    except TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Загрузка текста страницы не завершилась. Попробуйте позже.",
        ) from None

    return PageTextResponse(
        doc_id=doc_id,
        page_number=page_number,
        text=text,
    )


@router.post(
    "/documents/pages/batch",
    response_model=PageTextBatchResponse,
)
async def get_pages_text_batch(
    request_body: PageTextBatchRequest,
    *,
    deps: DocumentDepsDep,
) -> PageTextBatchResponse:
    """Пакетная загрузка текста страницы для нескольких документов.

    Используется UI при пустом поисковом запросе (режим «показать
    все»): вместо N HTTP-запросов к
    ``/api/documents/{id}/pages/{n}`` клиент отправляет один POST.

    Порядок обработки одного документа:

    1. ``get_document_info`` — получение метаданных (включая
       ``file_hash`` и ``page_count``).
    2. Проверка диапазона ``page_number``.
    3. ``get_page_text`` — чтение текста с ``file_hash`` в ключе
       LRU-кэша (шаг 3.2).

    Последовательный вызов ``get_document_info`` → ``get_page_text``
    для одного документа гарантирует, что ``file_hash``,
    переданный в кэш, соответствует тексту (нет race condition
    с переиндексацией). Между разными документами шаги выполняются
    параллельно через ``asyncio.gather``.

    Чтение текста обёрнуто в ``run_with_timeout`` с дескриптором
    ``document.page_load``. При таймауте для конкретного документа
    его идентификатор попадает в ``errors``, остальные документы
    обрабатываются независимо.

    Документы, отсутствующие в БД, и страницы вне диапазона
    попадают в ``errors`` (не в ``pages``).

    Исполнитель: ``api_executor`` (чтение из БД, не CPU-интенсивное;
    согласовано с одиночным GET-эндпоинтом ``/documents/{id}/pages/{n}``).
    """
    event_bus = require_event_bus(deps)
    loop = asyncio.get_running_loop()
    pages: dict[str, str] = {}
    errors: dict[str, str] = {}

    async def load_one(doc_id: str) -> None:
        """Обрабатывает один документ: метаданные → текст."""
        doc = await loop.run_in_executor(
            deps.api_executor,
            deps.search_engine.get_document_info,
            doc_id,
        )
        if doc is None:
            errors[doc_id] = "Документ не найден"
            return
        if request_body.page_number >= doc.page_count:
            errors[doc_id] = "Страница вне диапазона"
            return
        try:
            text = await run_with_timeout(
                loop.run_in_executor(
                    deps.api_executor,
                    deps.search_engine.get_page_text,
                    doc_id,
                    request_body.page_number,
                    doc.file_hash,
                ),
                operation="document.page_load",
                event_bus=event_bus,
                context=f"{doc_id}:{request_body.page_number}",
                recovery_action="Загрузка текста страницы прервана.",
            )
            pages[doc_id] = text
        except TimeoutError:
            errors[doc_id] = "Таймаут загрузки"

    results = await asyncio.gather(
        *[load_one(d) for d in request_body.doc_ids],
        return_exceptions=True,
    )
    for i, r in enumerate(results):
        if isinstance(r, Exception):
            errors[request_body.doc_ids[i]] = str(r)

    return PageTextBatchResponse(pages=pages, errors=errors)


@router.get("/documents/{doc_id}/download")
async def download_document(
    doc_id: str,
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Скачивает исходный PDF-файл документа.

    Файл ищется в каталоге РД, указанном в конфигурации.
    Авторизация не требуется.

    Защита от path traversal обеспечивается общей функцией
    ``_resolve_document_file``: итоговый путь должен находиться
    внутри ``rd_directory``.
    """
    loop = asyncio.get_running_loop()
    doc = await loop.run_in_executor(
        deps.api_executor,
        deps.search_engine.get_document_info,
        doc_id,
    )
    if doc is None:
        raise HTTPException(
            status_code=404,
            detail=f"Документ не найден: {doc_id}",
        )

    file_path = resolve_document_file(deps, doc)

    media_type, _ = mimetypes.guess_type(str(file_path))
    if media_type is None:
        media_type = "application/octet-stream"

    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=file_path.name,
        content_disposition_type="attachment",
    )


@router.get(
    "/documents/{doc_id}/editable/files",
    response_model=EditableFilesResponse,
)
@router.get(
    "/documents/{doc_id}/native/files",
    response_model=EditableFilesResponse,
    include_in_schema=False,
)
async def native_document_files(
    doc_id: str,
    *,
    deps: DocumentDepsDep,
) -> dict:
    """List editable/native copies linked to a document."""
    repository = getattr(deps, "editable_file_repository", None)
    if repository is None:
        record = resolve_native_file(deps, doc_id)
        return {
            "files": [{
                "id": None,
                "doc_id": doc_id,
                "file_path": str(record),
                "file_name": record.name,
                "extension": record.suffix.lower(),
                "role": "primary_native",
                "variant": "",
                "is_primary": True,
                "file_size": record.stat().st_size if record.is_file() else 0,
                "match_kind": "exact",
                "confidence": 1.0,
                "updated_at": "",
            }]
        }
    return {"files": repository.list_for_doc(doc_id)}


@router.get(
    "/documents/{doc_id}/editable/preview",
    response_model=EditablePreviewResponse,
)
@router.get(
    "/documents/{doc_id}/native/preview",
    response_model=EditablePreviewResponse,
    include_in_schema=False,
)
async def native_document_preview(
    doc_id: str,
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    """Return semantic HTML for DOCX/XLSX/XLS native files."""
    selected = file_id if isinstance(file_id, int) else None
    path = (
        resolve_editable_file(deps, doc_id, selected)
        if selected
        else resolve_native_file(deps, doc_id)
    )
    if is_archive(path):
        raise HTTPException(status_code=422, detail="Archive preview must use archive entries")
    executor = getattr(deps, "preview_executor", None) or getattr(deps, "api_executor", None)
    try:
        if executor is None:
            preview = NativePreviewService().read(path)
        else:
            preview = await asyncio.get_running_loop().run_in_executor(
                executor, NativePreviewService().read, path
            )
        payload = preview.as_dict()
        payload["warnings"] = [
            str(getattr(warning, "message", warning))
            for warning in payload.get("warnings", [])
        ]
        return payload
    except NativePreviewError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/documents/{doc_id}/editable/archive/tree",
    response_model=EditableArchiveTreeResponse,
    include_in_schema=False,
)
async def document_editable_archive_tree(
    doc_id: str,
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    """List archive entries without persisting archive metadata."""
    try:
        if isinstance(file_id, int):
            path = resolve_editable_file(deps, doc_id, file_id)
        else:
            path = resolve_native_file(deps, doc_id)
            if not is_archive(path):
                repo = getattr(deps, "editable_file_repository", None)
                record = repo.archive_for_doc(doc_id) if repo is not None else None
                if record is None:
                    return {"available": False, "count": 0, "entries": []}
                path = resolve_runtime_path(deps, str(record[0]))
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"available": False, "count": 0, "entries": []}
        raise
    if not is_archive(path):
        return {"available": False, "count": 0, "entries": []}
    service = ArchiveService(
        os.environ.get("DDS_DWG_ASSET_CACHE", Path(tempfile.gettempdir()) / "dds-dwg-assets")
    )
    try:
        executor = getattr(deps, "preview_executor", None) or getattr(deps, "api_executor", None)
        if executor is None:
            entries = [entry.as_dict() for entry in service.entries(path)]
        else:
            entries = await asyncio.get_running_loop().run_in_executor(
                executor,
                lambda: [entry.as_dict() for entry in service.entries(path)],
            )
    except ArchiveError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"available": True, "count": len(entries), "entries": entries}


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries",
    response_model=EditableArchiveTreeResponse,
)
async def editable_archive_entries(
    doc_id: str,
    archive_id: int,
    *,
    deps: DocumentDepsDep,
) -> dict:
    return await document_editable_archive_tree(doc_id, file_id=archive_id, deps=deps)


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries/preview",
    response_model=EditablePreviewResponse,
)
async def editable_archive_entry_preview(
    doc_id: str,
    archive_id: int,
    path: str = Query(min_length=1, max_length=1024),
    *,
    deps: DocumentDepsDep,
) -> dict:
    return await native_archive_entry_preview(
        doc_id,
        file_id=archive_id,
        path=path,
        deps=deps,
    )


@router.get(
    "/documents/{doc_id}/native/editable/archive/entry",
    response_model=EditablePreviewResponse,
    include_in_schema=False,
)
async def native_archive_entry_preview(
    doc_id: str,
    file_id: int = Query(ge=1),
    path: str = Query(min_length=1, max_length=1024),
    *,
    deps: DocumentDepsDep,
) -> dict:
    """Extract and preview a supported file from a selected archive."""
    archive = resolve_editable_file(deps, doc_id, file_id)
    if not is_archive(archive):
        raise HTTPException(status_code=422, detail="Выбранный файл не является архивом")
    service = ArchiveService(
        os.environ.get("DDS_DWG_ASSET_CACHE", Path(tempfile.gettempdir()) / "dds-dwg-assets")
    )
    try:
        executor = getattr(deps, "preview_executor", None) or getattr(deps, "api_executor", None)
        if executor is None:
            extracted = service.extract(archive, path)
        else:
            extracted = await asyncio.get_running_loop().run_in_executor(
                executor, service.extract, archive, path
            )
        if executor is None:
            preview = NativePreviewService().read(extracted)
        else:
            preview = await asyncio.get_running_loop().run_in_executor(
                executor, NativePreviewService().read, extracted
            )
        payload = preview.as_dict()
        payload["warnings"] = [
            str(getattr(warning, "message", warning))
            for warning in payload.get("warnings", [])
        ]
        return payload
    except (ArchiveError, NativePreviewError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/documents/{doc_id}/editable/download")
@router.get("/documents/{doc_id}/native", include_in_schema=False)
async def download_native_document(
    doc_id: str,
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Скачивает редактируемую копию документа (DWG/XLS/DOCX и т.п.)."""
    selected = file_id if isinstance(file_id, int) else None
    file_path = (
        resolve_editable_file(deps, doc_id, selected)
        if selected
        else resolve_native_file(deps, doc_id)
    )
    media_type, _ = mimetypes.guess_type(str(file_path))
    if media_type is None:
        media_type = "application/octet-stream"
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=file_path.name,
        content_disposition_type="attachment",
    )


@router.get("/documents/{doc_id}/pages/{page_number}/thumbnail")
async def thumbnail_document_page(
    doc_id: str,
    page_number: int,
    request: Request,
    *,
    deps: DocumentDepsDep,
) -> Response:
    """Возвращает лёгкий 96-dpi thumbnail страницы."""
    return await render_document_page(
        doc_id,
        page_number,
        dpi=96,
        deps=deps,
        request=request,
    )


@router.get("/documents/{doc_id}/pages/{page_number}/render")
async def render_document_page(
    doc_id: str,
    page_number: int,
    dpi: int = Query(default=300, ge=72, le=300),
    *,
    deps: DocumentDepsDep,
    request: Request,
) -> Response:
    """Возвращает PNG-рендер страницы документа.

    Рендер выполняется в ``scan_executor`` (не в ``api_executor``),
    чтобы не блокировать пул веб-запросов. Обёрнут в
    ``run_with_timeout`` с дескриптором ``render.page``.

    HTTP-кэш:

    - ``ETag: "<file_hash>-<page_number>-<dpi>"`` — при
      переиндексации файла ``file_hash`` меняется, кэш браузера
      инвалидируется автоматически.
    - ``Cache-Control: private, max-age=86400`` — приватный кэш
      браузера на 24 часа.

    Args:
        doc_id: Идентификатор документа.
        page_number: Номер страницы (0-based).
        dpi: Разрешение рендера (72..300).

    Returns:
        ``image/png`` с заголовками ``ETag`` и ``Cache-Control``.

    Raises:
        HTTPException 404: Документ или файл не найден.
        HTTPException 400: Номер страницы вне диапазона.
        HTTPException 500: Ошибка рендера.
        HTTPException 503: ``text_extractor`` не инициализирован.
        HTTPException 504: Таймаут рендера.
    """
    event_bus = require_event_bus(deps)
    loop = asyncio.get_running_loop()
    doc = await loop.run_in_executor(
        deps.api_executor,
        deps.search_engine.get_document_info,
        doc_id,
    )
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Документ не найден: {doc_id}")
    if page_number < 0 or page_number >= doc.page_count:
        raise HTTPException(
            status_code=400,
            detail=f"Номер страницы вне диапазона: 0–{doc.page_count - 1}",
        )
    abs_path = resolve_document_file(deps, doc)
    etag = f'"{doc.file_hash}-{page_number}-{dpi}"'
    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=304,
            headers={"ETag": etag, "Cache-Control": "private, no-cache"},
        )

    # Сужение типа: mypy не сохраняет narrowing атрибута ``deps.text_extractor``
    # внутри вложенной функции ``_do_render``. Копируем в локальную
    # переменную — после ``is None``-проверки она имеет тип non-None.
    text_extractor = deps.text_extractor
    if text_extractor is None:
        raise HTTPException(status_code=503, detail="Рендер недоступен.")

    cache = deps.render_cache
    cache_key = (doc.file_hash, page_number, dpi)

    def _do_render() -> bytes:
        document = text_extractor.open_document(str(abs_path))
        try:
            return document.render_page(page_number, dpi)
        finally:
            document.close()

    async def _render_png() -> bytes:
        if cache is not None:
            return await run_with_timeout(
                loop.run_in_executor(
                    deps.preview_executor,
                    cache.get_or_build,
                    cache_key,
                    _do_render,
                ),
                operation="render.page",
                event_bus=event_bus,
                context=f"{doc_id}:{page_number}",
                recovery_action="Рендер прерван по таймауту.",
            )
        return await run_with_timeout(
            loop.run_in_executor(deps.preview_executor, _do_render),
            operation="render.page",
            event_bus=event_bus,
            context=f"{doc_id}:{page_number}",
            recovery_action="Рендер прерван по таймауту.",
        )

    acquired = False
    semaphore = deps.render_semaphore
    try:
        # Ограничиваем одновременные PyMuPDF-рендеры. Ждать слот
        # бесконечно нельзя: при 500 клиентах очередь станет
        # минутной, поэтому возвращаем 503 после короткого ожидания.
        if semaphore is not None:
            try:
                await asyncio.wait_for(
                    semaphore.acquire(),
                    timeout=core_config.RENDER_QUEUE_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                raise HTTPException(
                    status_code=503,
                    detail="Сервер перегружен рендером. Повторите позже.",
                ) from None
            acquired = True
        if deps.render_socket:
            try:
                png_bytes = await render_via_unix_socket(
                    deps.render_socket,
                    str(abs_path),
                    page_number,
                    dpi,
                    doc.file_hash,
                )
            except Exception:
                # Render-worker мог не запуститься/умереть. Не оставляем
                # пользователя без preview: рендерим в процессе.
                png_bytes = await _render_png()
        else:
            png_bytes = await _render_png()
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Рендер не завершился.") from None
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка рендера: {e}") from e
    finally:
        if acquired and semaphore is not None:
            semaphore.release()

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={
            "ETag": etag,
            "Cache-Control": "private, no-cache",
        },
    )


@router.post(
    "/documents/{doc_id}/pages/{page_number}/highlights",
    response_model=HighlightsResponse,
)
async def get_page_highlights(
    doc_id: str,
    page_number: int,
    request_body: HighlightsRequest,
    *,
    deps: DocumentDepsDep,
) -> HighlightsResponse:
    """Возвращает прямоугольники подсветки для терминов на странице.

    Логика:

    1. Валидация документа и страницы.
    2. Проверка наличия всех необходимых сервисов.
    3. Получение или построение ``WordIndex`` (кэш в ``scan_executor``).
    4. Поиск терминов в нормализованном пространстве с опциональной
       диагностикой и коррекцией системы координат.
    5. При уверенности диагностики ``"high"`` или ``"medium"``
       публикуется событие ``CoordinateSystemAnomalyDetected``.
    6. Возврат списка bbox-ов в нормализованных координатах.

    Ответ **не кэшируется** на уровне HTTP: тело запроса меняется.
    Внутренний кэш ``WordIndexCache`` ускоряет повторные запросы.

    Raises:
        HTTPException 404: Документ или файл не найден.
        HTTPException 400: Номер страницы вне диапазона.
        HTTPException 422: Термин слишком длинный или содержит
            более 20 слов.
        HTTPException 500: Ошибка парсинга PDF.
        HTTPException 503: Сервис подсветки или ``text_extractor``
            не инициализирован.
        HTTPException 504: Таймаут построения индекса.
    """
    event_bus = require_event_bus(deps)
    loop = asyncio.get_running_loop()
    doc = await loop.run_in_executor(
        deps.api_executor,
        deps.search_engine.get_document_info,
        doc_id,
    )
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Документ не найден: {doc_id}")
    if page_number < 0 or page_number >= doc.page_count:
        raise HTTPException(
            status_code=400,
            detail=f"Номер страницы вне диапазона: 0–{doc.page_count - 1}",
        )
    abs_path = resolve_document_file(deps, doc)

    # Проверка наличия всех трёх сервисов, необходимых для подсветки.
    # Отсутствие любого из них — 503, а не падение с AttributeError.
    if (
        deps.word_index_cache is None
        or deps.highlights_service is None
        or deps.text_extractor is None
    ):
        raise HTTPException(status_code=503, detail="Подсветка недоступна.")

    try:
        index = await run_with_timeout(
            loop.run_in_executor(
                deps.preview_executor,
                build_or_get_word_index,
                deps,
                doc_id,
                page_number,
                doc.file_hash,
                abs_path,
            ),
            operation="render.highlights",
            event_bus=event_bus,
            context=f"{doc_id}:{page_number}",
            recovery_action="Подсветка недоступна.",
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Подсветка не завершилась.") from None

    highlights, applied_transform, transform_confidence = deps.highlights_service.search_highlights(
        index,
        request_body.terms,
        request_body.apply_transform,
    )

    # Публикация события об аномалии для аудита.
    if transform_confidence in ("high", "medium", "rotation"):
        event_bus.publish(
            CoordinateSystemAnomalyDetected(
                correlation_id="",
                source="API",
                stage="highlights",
                doc_id=doc_id,
                page_number=page_number,
                confidence=transform_confidence,
            )
        )

    boxes = [HighlightBox(x=h.x, y=h.y, w=h.w, h=h.h, term=h.term) for h in highlights]
    return HighlightsResponse(
        highlights=boxes,
        applied_transform=applied_transform,
        transform_confidence=transform_confidence,
    )


@router.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: str,
    confirm: bool = Query(
        default=False,
        description="Подтверждение удаления",
    ),
    *,
    deps: DocumentDepsDep,
    session: AdminSessionDep,
) -> dict:
    """Удаляет документ из индекса (только для администраторов).

    После удаления документа из БД инвалидируется LRU-кэш текста
    страниц (шаг 3.2 плана v5.0) через
    ``search_engine.invalidate_page_text_cache(doc_id)``. Это
    необходимо, так как после удаления ``file_hash`` документа
    более не доступен, и автоинвалидация по ключу кэша не
    сработает: оставшиеся записи могли бы быть возвращены
    при последующих обращениях.
    """
    # ``session`` используется как зависимость FastAPI для проверки
    # прав администратора; сама переменная не требуется в теле.
    _ = session

    if not confirm:
        return {
            "message": (
                f"Документ {doc_id} будет удалён из индекса. "
                f"Файл на диске останется. "
                f"Передайте confirm=true для подтверждения."
            ),
            "confirmed": False,
        }

    event_bus = require_event_bus(deps)
    loop = asyncio.get_running_loop()
    current_status = await loop.run_in_executor(
        deps.api_executor,
        deps.scan_orchestrator.get_scan_status,
    )
    if current_status.status.value == "running":
        raise HTTPException(
            status_code=409,
            detail="Удаление недоступно во время сканирования.",
        )

    try:
        await run_with_timeout(
            loop.run_in_executor(
                deps.scan_executor,
                deps.scan_orchestrator.remove_document,
                doc_id,
            ),
            operation="document.delete",
            event_bus=event_bus,
            context=doc_id,
            recovery_action="Удаление прервано по таймауту.",
        )
    except TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Удаление документа не завершилось.",
        ) from None
    # Инвалидация LRU-кэша текста страниц для удалённого документа.
    # См. docstring выше.
    deps.search_engine.invalidate_page_text_cache(doc_id)
    deps.search_engine.invalidate_search_cache()

    return {"message": f"Документ {doc_id} удалён из индекса.", "confirmed": True}
