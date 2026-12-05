"""Shared lightweight test fixtures (kept minimal)."""

from __future__ import annotations

import pytest
from tests.dwg.helpers import make_scene


@pytest.fixture
def scene_factory():
    return make_scene
