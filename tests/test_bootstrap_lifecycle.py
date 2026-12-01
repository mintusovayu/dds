"""Точечные тесты bootstrap startup/shutdown."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from dds_web.bootstrap import startup as startup_module
from dds_web.bootstrap.shutdown import shutdown_runtime


def _run(coro):
    """Запускает coroutine в отдельном loop, не конфликтуя со smoke."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def test_startup_runtime_wires_components(monkeypatch) -> None:
    calls: list[str] = []

    class FakeOrchestrator:
        def reset_stale_running_scans(self) -> None:
            calls.append("reset")

    class FakeDB:
        def get_db_path(self) -> str:
            return "/tmp/dds.db"

    components = SimpleNamespace(
        scan_orchestrator=FakeOrchestrator(),
        native_file_service=object(),
        db=FakeDB(),
    )
    runtime = SimpleNamespace(
        event_bus=SimpleNamespace(publish=lambda _event: calls.append("publish")),
        api_executor=object(),
        scan_executor=object(),
        preview_executor=object(),
        process_runner=object(),
    )
    runtime_context = SimpleNamespace(document_relation_service=object())
    app = SimpleNamespace(state=SimpleNamespace())

    monkeypatch.setattr(startup_module, "load_config", lambda _: {"dds": {}})
    monkeypatch.setattr(startup_module, "configure_dds_logging", lambda *_: None)

    async def fake_runtime(_level):
        calls.append("runtime")
        return runtime

    monkeypatch.setattr(startup_module, "create_runtime", fake_runtime)
    monkeypatch.setattr(
        startup_module,
        "create_components_with_recovery",
        lambda *_args: SimpleNamespace(
            components=components,
            db_override=None,
            degraded_reason="",
        ),
    )
    import dds_web.bootstrap as bootstrap_pkg

    monkeypatch.setattr(bootstrap_pkg, "initialize_modules", lambda *_: calls.append("modules"))
    monkeypatch.setattr(startup_module, "create_auth_service", lambda *_, **__: object())
    monkeypatch.setattr(startup_module, "configure_auto_login", lambda *_: object())
    monkeypatch.setattr(startup_module, "create_api_context", lambda **_: runtime_context)

    async def noop(*_args, **_kwargs) -> None:
        return None

    monkeypatch.setattr(startup_module, "session_cleanup_loop", noop)
    monkeypatch.setattr(startup_module, "secondary_recovery_job", noop)
    monkeypatch.setattr(startup_module, "native_refresh_job", noop)
    monkeypatch.setattr(startup_module, "relation_refresh_loop", noop)
    monkeypatch.setattr(
        startup_module,
        "bind_app_state",
        lambda *_args, **_kwargs: calls.append("bind"),
    )

    _run(startup_module.startup_runtime(app, "config.json", lambda: None))

    assert calls == ["runtime", "modules", "reset", "bind", "publish"]


def test_shutdown_runtime_stops_in_order() -> None:
    calls: list[str] = []

    class FakeTask:
        def cancel(self) -> None:
            calls.append("cancel")

        def __await__(self):
            if False:
                yield
            return None

    class FakeExecutor:
        def shutdown(self, *, wait, cancel_futures) -> None:
            calls.append("executor")

    class FakeRunner:
        async def close(self, *, shutdown_timeout) -> None:
            calls.append("runner")

    class FakeEventBus:
        def publish(self, event) -> None:
            calls.append("publish")

        async def stop(self) -> None:
            calls.append("bus-stop")

    class FakeSubscriber:
        async def stop(self) -> None:
            calls.append("log-stop")

    class FakeModuleLifecycle:
        def shutdown_all(self) -> None:
            calls.append("modules")

    class FakeDB:
        def close(self) -> None:
            calls.append("db")

    class FakeOrchestrator:
        def cancel_scan(self) -> None:
            calls.append("scan-cancel")

        async def drain_writers(self, timeout: float) -> None:
            _ = timeout
            calls.append("drain")

    class FakeCache:
        def clear(self) -> None:
            calls.append("cache")

    class FakeSupervisor:
        async def stop(self) -> None:
            calls.append("scan-worker-stop")

    state = SimpleNamespace(
        api_context=SimpleNamespace(get_scan_task=lambda: None),
        scan_worker_supervisor=FakeSupervisor(),
        components=SimpleNamespace(
            scan_orchestrator=FakeOrchestrator(),
            module_lifecycle=FakeModuleLifecycle(),
            db=FakeDB(),
        ),
        event_bus=FakeEventBus(),
        logging_subscriber=FakeSubscriber(),
        api_executor=FakeExecutor(),
        scan_executor=FakeExecutor(),
        preview_executor=FakeExecutor(),
        process_runner=FakeRunner(),
        word_index_cache=FakeCache(),
        relation_refresh_task=FakeTask(),
        secondary_recovery_task=None,
        native_refresh_task=None,
        session_cleanup_task=None,
    )
    app = SimpleNamespace(state=state)

    _run(shutdown_runtime(app))

    assert calls == [
        "publish",
        "cancel",
        "scan-cancel",
        "drain",
        "scan-worker-stop",
        "modules",
        "cache",
        "runner",
        "executor",
        "executor",
        "executor",
        "db",
        "publish",
        "log-stop",
        "bus-stop",
    ]


def test_startup_failure_rolls_back_resources(tmp_path, monkeypatch) -> None:
    closed: list[str] = []

    class FakeWriter:
        async def close(self) -> None:
            closed.append("runner")

    class FakeExecutor:
        def shutdown(self, *, wait, cancel_futures) -> None:
            _ = wait, cancel_futures
            closed.append("executor")

    class FakeBus:
        def publish(self, _event) -> None:
            return None

        async def stop(self) -> None:
            closed.append("bus")

    class FakeDB:
        def get_db_path(self) -> str:
            return str(tmp_path / "dds.db")

        def close(self) -> None:
            closed.append("db")

    class FakeOrchestrator:
        def set_scan_event_store(self, _store) -> None:
            return None

        def set_secondary_lease(self, _lease) -> None:
            return None

        def reset_stale_running_scans(self) -> None:
            return None

    components = SimpleNamespace(
        db=FakeDB(),
        scan_orchestrator=FakeOrchestrator(),
        native_file_service=object(),
    )
    runtime = SimpleNamespace(
        event_bus=FakeBus(),
        api_executor=FakeExecutor(),
        scan_executor=FakeExecutor(),
        preview_executor=FakeExecutor(),
        process_runner=FakeWriter(),
    )

    async def fake_runtime(_level):
        return runtime

    monkeypatch.setattr(startup_module, "load_config", lambda _: {"dds": {"db_path": str(tmp_path / "dds.db")}})
    monkeypatch.setattr(startup_module, "configure_dds_logging", lambda *_: None)
    monkeypatch.setattr(startup_module, "resolve_log_file_path", lambda *_: tmp_path / "dds.log")
    monkeypatch.setattr(startup_module, "create_runtime", fake_runtime)
    monkeypatch.setattr(
        startup_module,
        "create_components_with_recovery",
        lambda *_args: SimpleNamespace(components=components, db_override=None, degraded_reason=""),
    )
    import dds_web.bootstrap as bootstrap_pkg

    monkeypatch.setattr(
        bootstrap_pkg,
        "initialize_modules",
        lambda *_args: (_ for _ in ()).throw(RuntimeError("module init failed")),
    )
    app = SimpleNamespace(state=SimpleNamespace())
    try:
        _run(startup_module.startup_runtime(app, "config.json", lambda: None))
    except RuntimeError as exc:
        assert "module init failed" in str(exc)
    else:
        raise AssertionError("startup failure did not propagate")
    assert "db" in closed
    assert "bus" in closed
    assert "runner" in closed
    assert "executor" in closed


def test_startup_outbox_failure_falls_back_to_live_bus(tmp_path, monkeypatch) -> None:
    class FakeDB:
        def get_db_path(self) -> str:
            return str(tmp_path / "dds.db")

        def close(self) -> None:
            return None

    class FakeOrchestrator:
        def set_scan_event_store(self, _store) -> None:
            return None

        def set_secondary_lease(self, _lease) -> None:
            return None

        def reset_stale_running_scans(self) -> None:
            return None

    components = SimpleNamespace(
        db=FakeDB(),
        scan_orchestrator=FakeOrchestrator(),
        native_file_service=object(),
        tag_lookup_service=None,
    )
    runtime = SimpleNamespace(
        event_bus=SimpleNamespace(publish=lambda _event: None, stop=lambda: None),
        api_executor=None,
        scan_executor=None,
        preview_executor=None,
        process_runner=SimpleNamespace(close=lambda: None),
    )

    async def fake_runtime(_level):
        return runtime

    async def noop(*_args, **_kwargs):
        return None

    monkeypatch.setattr(startup_module, "load_config", lambda _: {"dds": {"db_path": str(tmp_path / "dds.db")}})
    monkeypatch.setattr(startup_module, "configure_dds_logging", lambda *_: None)
    monkeypatch.setattr(startup_module, "resolve_log_file_path", lambda *_: tmp_path / "dds.log")
    monkeypatch.setattr(startup_module, "create_runtime", fake_runtime)
    monkeypatch.setattr(startup_module, "SqliteScanEventStore", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("outbox down")))
    monkeypatch.setattr(
        startup_module,
        "create_components_with_recovery",
        lambda *_a: SimpleNamespace(components=components, db_override=None, degraded_reason=""),
    )
    import dds_web.bootstrap as bootstrap_pkg

    monkeypatch.setattr(bootstrap_pkg, "initialize_modules", lambda *_: None)
    monkeypatch.setattr(startup_module, "create_auth_service", lambda *_, **__: object())
    monkeypatch.setattr(startup_module, "configure_auto_login", lambda *_: object())
    monkeypatch.setattr(startup_module, "create_api_context", lambda **_: SimpleNamespace(document_relation_service=object()))
    monkeypatch.setattr(startup_module, "session_cleanup_loop", noop)
    monkeypatch.setattr(startup_module, "secondary_recovery_job", noop)
    monkeypatch.setattr(startup_module, "native_refresh_job", noop)
    monkeypatch.setattr(startup_module, "relation_refresh_loop", noop)
    monkeypatch.setattr(startup_module, "bind_app_state", lambda *_a, **_k: None)
    app = SimpleNamespace(state=SimpleNamespace())

    _run(startup_module.startup_runtime(app, "config.json", lambda: None))

    assert app.state.sse_event_bus is None
    assert app.state.scan_event_store is None
