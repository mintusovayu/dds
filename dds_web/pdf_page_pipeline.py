"""Shared PNG page-render pipeline for PDF and Office-PDF previews."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from concurrent.futures import Executor
from pathlib import Path

from dds_core.application.memory_guard import MemoryLimitError, reserve_memory
from dds_core.application.render_cache import PageRenderCache
from dds_core.application.timeout_guard import run_with_timeout
from dds_core.domain import config as core_config
from dds_core.domain.documents import ITextExtractor
from dds_core.domain.event_bus import IEventBus


class PdfPageQueueFullError(RuntimeError):
    """The render semaphore did not become available in time."""


class PdfPageEncryptedError(RuntimeError):
    """The PDF is password-protected."""


async def render_pdf_page_png(
    *,
    text_extractor: ITextExtractor,
    executor: Executor | None,
    render_cache: PageRenderCache | None,
    render_semaphore: asyncio.Semaphore | None,
    event_bus: IEventBus | None,
    pdf_path: str | Path,
    page_number: int,
    dpi: int,
    cache_key: tuple[str, int, int],
    operation: str,
    context: str,
    socket_renderer: Callable[[], Awaitable[bytes]] | None = None,
) -> bytes:
    """Render one PDF page with one cache/semaphore/timeout policy.

    ``socket_renderer`` is optional: the main PDF route can use the
    render-worker Unix socket and fall back to in-process PyMuPDF.
    """
    loop = asyncio.get_running_loop()
    acquired = False
    try:
        if render_semaphore is not None:
            try:
                await asyncio.wait_for(
                    render_semaphore.acquire(),
                    timeout=core_config.RENDER_QUEUE_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                raise PdfPageQueueFullError("Сервер перегружен рендером. Повторите позже.") from None
            acquired = True

        def _render() -> bytes:
            with reserve_memory(64 * 1024 * 1024):
                document = text_extractor.open_document(str(pdf_path))
                try:
                    if getattr(document, "is_encrypted", lambda: False)():
                        raise PdfPageEncryptedError("PDF защищён паролем.")
                    return document.render_page(page_number, dpi)
                finally:
                    document.close()

        async def _build() -> bytes:
            if render_cache is not None:
                if executor is not None:
                    return await loop.run_in_executor(
                        executor,
                        render_cache.get_or_build,
                        cache_key,
                        _render,
                    )
                return await asyncio.to_thread(render_cache.get_or_build, cache_key, _render)
            if executor is not None:
                return await loop.run_in_executor(executor, _render)
            return await asyncio.to_thread(_render)

        async def _with_timeout(awaitable: Awaitable[bytes]) -> bytes:
            if event_bus is not None:
                return await run_with_timeout(
                    awaitable,
                    operation=operation,
                    event_bus=event_bus,
                    context=context,
                    recovery_action="Рендер страницы прерван по таймауту.",
                )
            timeout = core_config.OPERATION_TIMEOUTS.get(operation, 30.0)
            return await asyncio.wait_for(awaitable, timeout=timeout)

        if socket_renderer is not None:
            try:
                return await socket_renderer()
            except Exception:
                # Render-worker could not start; use the same process/cache path.
                pass
        return await _with_timeout(_build())
    except PdfPageQueueFullError:
        raise
    except MemoryLimitError:
        raise
    finally:
        if acquired and render_semaphore is not None:
            render_semaphore.release()


__all__ = ["PdfPageEncryptedError", "PdfPageQueueFullError", "render_pdf_page_png"]
