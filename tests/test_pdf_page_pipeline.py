"""Shared PDF page pipeline: cache, encryption and queue behavior."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from dds_core.application.render_cache import PageRenderCache
from dds_web.pdf_page_pipeline import (
    PdfPageEncryptedError,
    PdfPageQueueFullError,
    render_pdf_page_png,
)


class _Doc:
    def __init__(self, encrypted: bool = False) -> None:
        self.encrypted = encrypted

    def is_encrypted(self) -> bool:
        return self.encrypted

    def render_page(self, page: int, dpi: int) -> bytes:
        return f"png:{page}:{dpi}".encode()

    def close(self) -> None:
        pass


class _Extractor:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc
        self.calls = 0

    def open_document(self, path: str) -> _Doc:
        self.calls += 1
        return self.doc


def _run(extractor: _Extractor, cache: PageRenderCache | None = None, semaphore=None):
    return asyncio.run(
        render_pdf_page_png(
            text_extractor=extractor,
            executor=ThreadPoolExecutor(max_workers=1),
            render_cache=cache,
            render_semaphore=semaphore,
            event_bus=None,
            pdf_path=Path("x.pdf"),
            page_number=0,
            dpi=150,
            cache_key=("k", 0, 150),
            operation="render.page",
            context="x",
        )
    )


def test_pipeline_uses_cache() -> None:
    extractor = _Extractor(_Doc())
    cache = PageRenderCache(max_entries=4, max_bytes=1024)
    assert _run(extractor, cache) == b"png:0:150"
    assert _run(extractor, cache) == b"png:0:150"
    assert extractor.calls == 1


def test_pipeline_rejects_encrypted_pdf() -> None:
    with pytest.raises(PdfPageEncryptedError):
        _run(_Extractor(_Doc(encrypted=True)))


def test_pipeline_queue_full(monkeypatch: pytest.MonkeyPatch) -> None:
    import dds_web.pdf_page_pipeline as pipeline

    async def scenario() -> None:
        semaphore = asyncio.Semaphore(1)
        await semaphore.acquire()
        monkeypatch.setattr(pipeline.core_config, "RENDER_QUEUE_TIMEOUT_SECONDS", 0.01)
        try:
            with pytest.raises(PdfPageQueueFullError):
                await render_pdf_page_png(
                    text_extractor=_Extractor(_Doc()),
                    executor=None,
                    render_cache=None,
                    render_semaphore=semaphore,
                    event_bus=None,
                    pdf_path=Path("x.pdf"),
                    page_number=0,
                    dpi=150,
                    cache_key=("k", 0, 150),
                    operation="render.page",
                    context="x",
                )
        finally:
            semaphore.release()

    asyncio.run(scenario())
