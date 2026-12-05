"""DWG API must be mounted in the production /api aggregator."""

from dds_web.api import router
from dds_web.routers.dwg import router as dwg_router


def test_dwg_router_is_mounted() -> None:
    assert any(
        getattr(route, "original_router", None) is dwg_router
        for route in router.routes
    )
