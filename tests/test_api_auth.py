"""API auth boundary: public probes only, all data routes require a session."""

from __future__ import annotations

from dds_web.api import router as api_router
from dds_web.auth import SESSION_COOKIE_NAME, AuthService
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _dep_call(dep):
    return getattr(dep, "call", None) or getattr(dep, "dependency", None)


def _routes(router, prefix="", inherited=None):
    inherited = list(inherited or [])
    for route in router.routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            context = getattr(route, "include_context", None)
            child_prefix = prefix + (getattr(context, "prefix", "") if context else "")
            child_deps = inherited + list(getattr(context, "dependencies", []) or [])
            yield from _routes(included, child_prefix, child_deps)
        else:
            yield prefix + getattr(route, "path", ""), route, inherited


def _client() -> TestClient:
    app = FastAPI()
    app.state.auth_service = AuthService(session_ttl_seconds=60)
    app.include_router(api_router)
    return TestClient(app)


def test_health_probes_are_public() -> None:
    client = _client()
    assert client.get("/api/healthz").status_code == 200
    # readyz needs runtime deps, but auth must not reject it first.
    assert client.get("/api/readyz").status_code != 401


def test_data_api_rejects_missing_session() -> None:
    client = _client()
    response = client.get("/api/search", params={"q": "test"})
    assert response.status_code == 401


def test_data_api_accepts_valid_session_cookie() -> None:
    client = _client()
    auth: AuthService = client.app.state.auth_service
    auth.add_user("api_user", "SecurePass1234!")
    token = auth.create_session_for_user("api_user")
    assert token is not None
    client.cookies.set(SESSION_COOKIE_NAME, token)
    response = client.get("/api/search", params={"q": "test"})
    assert response.status_code != 401


def test_every_non_public_api_route_has_auth_dependency() -> None:
    from dds_web.api import router
    from dds_web.auth import require_api_session

    public = {"/api/healthz", "/api/readyz"}
    missing: list[str] = []
    for path, route, inherited in _routes(router):
        if not path or path in public:
            continue
        dependencies = list(inherited)
        dependencies += list(getattr(getattr(route, "dependant", None), "dependencies", []))
        calls = [_dep_call(item) for item in dependencies]
        if require_api_session not in calls:
            missing.append(path)
    assert not missing, f"API routes without auth: {missing}"


def test_scan_start_and_cancel_require_admin_dependency() -> None:
    from dds_web.api import router
    from dds_web.auth import require_admin

    needed = {"/api/scan/start", "/api/scan/cancel"}
    found: dict[str, bool] = {}
    for path, route, inherited in _routes(router):
        if path not in needed:
            continue
        dependencies = list(inherited)
        dependencies += list(getattr(getattr(route, "dependant", None), "dependencies", []))
        found[path] = require_admin in [_dep_call(item) for item in dependencies]
    assert found == dict.fromkeys(needed, True)


def test_sensitive_api_routes_require_admin_dependency() -> None:
    from dds_web.api import router
    from dds_web.auth import require_admin

    sensitive = {
        "/api/settings",
        "/api/system/file-names-export",
        "/api/system/file-names-export/download",
        "/api/system/rb-doc-card/preview",
        "/api/system/rb-doc-card/apply",
        "/api/system/tqr-registry/upload",
        "/api/system/logs",
        "/api/system/logs/download",
        "/api/system/logs/archive",
        "/api/database/health",
        "/api/database/restore/candidates",
        "/api/database/restore",
        "/api/database/backup",
        "/api/diagnostics",
        "/api/system/metrics",
        "/api/system/alerts",
        "/api/scan/start",
        "/api/scan/cancel",
    }
    seen: set[str] = set()
    missing: list[str] = []
    for path, route, inherited in _routes(router):
        if path not in sensitive:
            continue
        seen.add(path)
        dependencies = list(inherited)
        dependencies += list(getattr(getattr(route, "dependant", None), "dependencies", []))
        if require_admin not in [_dep_call(item) for item in dependencies]:
            missing.append(path)
    assert seen == sensitive
    assert not missing, f"admin dependency missing: {missing}"


def test_readyz_public_response_has_no_deployment_details(tmp_path) -> None:
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    from dds_web.routers.system import readyz

    db = tmp_path / "dds.db"
    db.write_bytes(b"")
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        payload = asyncio.run(
            readyz(
                deps=SimpleNamespace(
                    database_maintenance_service=None,
                    active_db_path=str(db),
                    original_db_path=str(db),
                    api_executor=executor,
                )
            )
        )
    finally:
        executor.shutdown(wait=True)
    assert payload.model_dump() == {"status": "ready"}
