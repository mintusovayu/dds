"""Shared lightweight test fixtures (kept minimal)."""

from __future__ import annotations

import pytest
from tests.dwg.helpers import make_scene


@pytest.fixture
def scene_factory():
    return make_scene


def pytest_collection_modifyitems(config, items) -> None:
    """Run browser smoke tests last.

    Playwright's sync API leaves an event loop in the main thread. Keeping
    smoke tests at the end avoids a global asyncio.run monkeypatch that
    previously masked teardown bugs.
    """
    items.sort(key=lambda item: "/smoke/" in str(item.fspath))
