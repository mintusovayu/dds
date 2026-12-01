"""Тест потоковой отдачи файла без Range."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dds_web.routers.documents import _stream_download


def _run(coro):
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def test_stream_download_ignores_range_and_returns_full_file(tmp_path: Path) -> None:
    path = tmp_path / "file.pdf"
    path.write_bytes(b"full-pdf-content")

    async def scenario() -> None:
        response = _stream_download(path, "file.pdf", "application/octet-stream")
        assert response.headers["accept-ranges"] == "none"
        assert "attachment" in response.headers["content-disposition"]
        body = b"".join([chunk async for chunk in response.body_iterator])
        assert body == b"full-pdf-content"

    _run(scenario())
