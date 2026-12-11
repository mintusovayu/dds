"""Read-only DWG viewer API.

The concrete HTTP handlers live in ``dwg_assets`` and ``dwg_scene``;
this module keeps the public router/re-export surface and includes both
sub-routers. Shared helpers live in ``dwg_common`` so the three modules
form a DAG instead of importing each other at function scope.
"""

from __future__ import annotations

from fastapi import APIRouter

from .dwg_assets import router as dwg_assets_router
from .dwg_common import _resolve_underlay_path  # noqa: F401 - legacy test surface
from .dwg_scene import (
    dwg_bootstrap,
    dwg_mesh,
    dwg_meta,
    dwg_scene,
    dwg_tile,
)
from .dwg_scene import router as dwg_scene_router

router = APIRouter()
router.include_router(dwg_assets_router)
router.include_router(dwg_scene_router)

__all__ = [
    "dwg_bootstrap",
    "dwg_mesh",
    "dwg_meta",
    "dwg_scene",
    "dwg_tile",
]
