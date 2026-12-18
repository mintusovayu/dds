"""Document page text, render, highlights and delete endpoints."""

from __future__ import annotations

import asyncio
import mimetypes

from dds_core.application.memory_guard import MemoryLimitError, check_memory_limit
from dds_core.application.timeout_guard import run_with_timeout
from dds_core.application.unix_render_client import render_via_unix_socket
from dds_core.domain import config as core_config
from dds_core.domain.events import CoordinateSystemAnomalyDetected
from dds_web.api_errors import ApiError, ErrorCode
from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, Response

from ..auth import AdminSessionDep
from ..context import DocumentDepsDep, require_event_bus
from ..document_paths import (
    resolve_document_file,
)
from ..documents import build_or_get_word_index
from ..pdf_page_pipeline import (
    PdfPageEncryptedError,
    PdfPageQueueFullError,
    render_pdf_page_png,
)
from ..scan_admin import scan_admin
from ..schemas.documents import (
    DeleteDocumentResponse,
    HighlightBox,
    HighlightsRequest,
    HighlightsResponse,
    PageTextBatchRequest,
    PageTextBatchResponse,
    PageTextResponse,
)

router = APIRouter()

# Bump when the page-render pipeline changes in a way that invalidates
# previously cached PNGs (fonts, block/vector handling, compositing).
RENDER_PIPELINE_VERSION = "2"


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
    try:
        check_memory_limit()
    except MemoryLimitError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc
    event_bus = require_event_bus(deps)
    loop = asyncio.get_running_loop()
    doc = await loop.run_in_executor(
        deps.api_executor,
        deps.search_engine.get_document_info,
        doc_id,
    )
    if doc is None:
        raise ApiError(
            status_code=404,
            detail=f"Документ не найден: {doc_id}",
        )
    if page_number < 0 or page_number >= doc.page_count:
        raise ApiError(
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
        raise ApiError(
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
        raise ApiError(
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


@router.get("/documents/{doc_id}/preview.pdf")
async def preview_document_pdf(
    doc_id: str,
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Return the source PDF inline for the vector PDF.js viewport."""
    loop = asyncio.get_running_loop()
    doc = await loop.run_in_executor(
        deps.api_executor,
        deps.search_engine.get_document_info,
        doc_id,
    )
    if doc is None:
        raise ApiError(status_code=404, detail=f"Документ не найден: {doc_id}")
    file_path = resolve_document_file(deps, doc)
    media_type, _ = mimetypes.guess_type(str(file_path))
    return FileResponse(
        path=str(file_path),
        media_type=media_type or "application/pdf",
        filename=file_path.name,
        content_disposition_type="inline",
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

    - ``ETag: "<pipeline>-<file_hash>-<size>-<mtime_ns>-<page>-<dpi>"`` —
      меняется при изменении файла на диске, переиндексации и изменении
      пайплайна рендера.
    - ``Cache-Control: private, no-cache`` — браузер ревалидирует
      PNG по ETag, поэтому старый PNG после обновления рендера
      не залипает.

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
        raise ApiError(status_code=404, detail=f"Документ не найден: {doc_id}")
    if page_number < 0 or page_number >= doc.page_count:
        raise ApiError(
            status_code=400,
            detail=f"Номер страницы вне диапазона: 0–{doc.page_count - 1}",
        )
    if doc.file_size > core_config.MAX_DOCUMENT_SIZE_MB * 1024 * 1024:
        raise ApiError(413, ErrorCode.PDF_TOO_LARGE, "PDF слишком большой для рендера.")
    abs_path = resolve_document_file(deps, doc)
    try:
        disk = abs_path.stat()
        disk_identity = f"{disk.st_size}-{disk.st_mtime_ns}"
    except OSError:
        disk_identity = str(doc.file_hash)
    render_version = f"{RENDER_PIPELINE_VERSION}-{doc.file_hash}-{disk_identity}"
    etag = f'"{render_version}-{page_number}-{dpi}"'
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
        raise ApiError(status_code=503, detail="Рендер недоступен.")

    cache_key = (render_version, page_number, dpi)
    socket_renderer = None
    socket_path = deps.render_socket
    if socket_path:

        async def _socket_render() -> bytes:
            assert socket_path is not None
            return await render_via_unix_socket(
                socket_path,
                str(abs_path),
                page_number,
                dpi,
                render_version,
            )

        socket_renderer = _socket_render
    try:
        png_bytes = await render_pdf_page_png(
            text_extractor=text_extractor,
            executor=deps.preview_executor,
            render_cache=deps.render_cache,
            render_semaphore=deps.render_semaphore,
            event_bus=event_bus,
            pdf_path=abs_path,
            page_number=page_number,
            dpi=dpi,
            cache_key=cache_key,
            operation="render.page",
            context=f"{doc_id}:{page_number}",
            socket_renderer=socket_renderer,
        )
    except PdfPageQueueFullError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc
    except PdfPageEncryptedError as exc:
        raise ApiError(422, ErrorCode.PDF_ENCRYPTED, str(exc)) from exc
    except TimeoutError:
        raise ApiError(status_code=504, detail="Рендер не завершился.") from None
    except MemoryLimitError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise ApiError(status_code=500, detail=f"Ошибка рендера: {exc}") from exc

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
        raise ApiError(status_code=404, detail=f"Документ не найден: {doc_id}")
    if page_number < 0 or page_number >= doc.page_count:
        raise ApiError(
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
        raise ApiError(status_code=503, detail="Подсветка недоступна.")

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
        raise ApiError(status_code=504, detail="Подсветка не завершилась.") from None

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


@router.delete("/documents/{doc_id}", response_model=DeleteDocumentResponse)
async def delete_document(
    doc_id: str,
    confirm: bool = Query(
        default=False,
        description="Подтверждение удаления",
    ),
    *,
    deps: DocumentDepsDep,
    session: AdminSessionDep,
) -> DeleteDocumentResponse:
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
        return DeleteDocumentResponse(
            message=(
                f"Документ {doc_id} будет удалён из индекса. "
                f"Файл на диске останется. "
                f"Передайте confirm=true для подтверждения."
            ),
            confirmed=False,
        )

    event_bus = require_event_bus(deps)
    loop = asyncio.get_running_loop()
    current_status = await loop.run_in_executor(
        deps.api_executor,
        deps.scan_orchestrator.get_scan_status,
    )
    if current_status.status.value == "running":
        raise ApiError(
            status_code=409,
            detail="Удаление недоступно во время сканирования.",
        )

    try:
        await run_with_timeout(
            loop.run_in_executor(
                deps.scan_executor,
                scan_admin(deps.scan_orchestrator).remove_document,
                doc_id,
            ),
            operation="document.delete",
            event_bus=event_bus,
            context=doc_id,
            recovery_action="Удаление прервано по таймауту.",
        )
    except TimeoutError:
        raise ApiError(
            status_code=504,
            detail="Удаление документа не завершилось.",
        ) from None
    # Инвалидация LRU-кэша текста страниц для удалённого документа.
    # См. docstring выше.
    deps.search_engine.invalidate_page_text_cache(doc_id)
    deps.search_engine.invalidate_search_cache()

    return DeleteDocumentResponse(message=f"Документ {doc_id} удалён из индекса.", confirmed=True)
