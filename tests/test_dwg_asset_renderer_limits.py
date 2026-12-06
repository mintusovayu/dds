"""Raster pixel/dimension guards for DWG underlays."""

from __future__ import annotations

import pytest
from dds_core.infrastructure.dwg_asset_renderer import (
    _MAX_DIMENSION,
    _MAX_PIXELS,
    _check_pixmap,
)


def test_valid_pixmap_passes() -> None:
    _check_pixmap(type("P", (), {"width": 10, "height": 10})())


@pytest.mark.parametrize(
    "pixmap",
    [
        type("P", (), {"width": 0, "height": 10})(),
        type("P", (), {"width": _MAX_DIMENSION + 1, "height": 10})(),
        type("P", (), {"width": _MAX_PIXELS, "height": 2})(),
    ],
)
def test_invalid_pixmaps_are_rejected(pixmap: object) -> None:
    with pytest.raises(ValueError):
        _check_pixmap(pixmap)
