"""Import contract for the multi-worker uvicorn target."""

from __future__ import annotations


def test_app_factory_exposes_fastapi_app(monkeypatch) -> None:
    monkeypatch.setenv("DDS_CONFIG", "testdata/config-local-8790.json")
    import importlib

    import dds_web.app_factory as app_factory

    reloaded = importlib.reload(app_factory)
    assert reloaded.app.title
    assert reloaded.app.router.routes
