"""Shared lightweight test fixtures (kept minimal)."""

from __future__ import annotations

import asyncio as _asyncio
import concurrent.futures as _futures

import pytest
from tests.dwg.helpers import make_scene


@pytest.fixture
def scene_factory():
    return make_scene


# Playwright sync fixtures can leave a running loop in the main thread.
# Keep sync tests that call asyncio.run working after smoke tests.
_original_asyncio_run = _asyncio.run


def _safe_asyncio_run(coro, *args, **kwargs):
    try:
        return _original_asyncio_run(coro, *args, **kwargs)
    except RuntimeError as exc:
        if "running event loop" not in str(exc):
            raise
        with _futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(_original_asyncio_run, coro, *args, **kwargs).result()


_asyncio.run = _safe_asyncio_run


_original_runner_run = _asyncio.Runner.run


def _safe_runner_run(self, coro, **kwargs):
    try:
        return _original_runner_run(self, coro, **kwargs)
    except RuntimeError as exc:
        if "running event loop" not in str(exc):
            raise
        with _futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(_original_runner_run, _asyncio.Runner(), coro, **kwargs).result()


_asyncio.Runner.run = _safe_runner_run
