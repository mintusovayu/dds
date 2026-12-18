"""Guardrails архитектурных правил DDS."""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPLICATION = ROOT / "dds_core" / "application"
ROUTERS = ROOT / "dds_web" / "routers"

_SQL_CALLS = {"execute", "execute_write", "execute_write_many"}
_LEGACY_SQL_ALLOWLIST = {
    "module_loader.py",
    "module_lifecycle.py",
    "reference_data_initializer.py",
    # Existing direct scan_state update; must be moved to a repository
    # when ScanDirectory receives one. Kept explicit to prevent growth.
}

_SQL_LITERAL_RE = re.compile(
    r"^\s*(?:SELECT\s+.+?\s+FROM|WITH\s+\w+\s+AS|INSERT\s+INTO|"
    r"REPLACE\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|"
    r"CREATE\s+(?:TABLE|INDEX|VIRTUAL)|DROP\s+(?:TABLE|INDEX)|"
    r"ALTER\s+TABLE|PRAGMA\s+\w+)\b",
    re.I | re.S,
)


def _sql_files() -> set[str]:
    found: set[str] = set()
    for path in APPLICATION.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in _SQL_CALLS
            ):
                found.add(path.relative_to(APPLICATION).as_posix())
                break
    return found


def test_no_new_sql_in_application() -> None:
    unexpected = _sql_files() - _LEGACY_SQL_ALLOWLIST
    assert not unexpected, (
        f"SQL в application вне legacy-allowlist: {sorted(unexpected)}; используйте repository"
    )


def test_routers_do_not_import_infrastructure() -> None:
    violations: list[str] = []
    for path in ROUTERS.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("dds_core.infrastructure"):
                    violations.append(f"{path.name}: {node.module}")
                if node.module.split(".", 1)[0] in {"fitz", "PIL", "sqlite3"}:
                    violations.append(f"{path.name}: {node.module}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("dds_core.infrastructure"):
                        violations.append(f"{path.name}: {alias.name}")
                    if alias.name.split(".", 1)[0] in {"fitz", "PIL", "sqlite3"}:
                        violations.append(f"{path.name}: {alias.name}")
    assert not violations, f"routers импортируют infrastructure: {violations}"


_WEB_INFRA_ALLOWED = {
    "dds_web/lifespan.py",
    *{str(path.relative_to(ROOT)) for path in (ROOT / "dds_web" / "bootstrap").glob("*.py")},
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    result: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            result.add(node.module)
        elif isinstance(node, ast.Import):
            result.update(alias.name for alias in node.names)
    return result


def test_web_infrastructure_imports_only_in_composition_root() -> None:
    violations: list[str] = []
    for path in (ROOT / "dds_web").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        rel = str(path.relative_to(ROOT))
        for module in _imports(path):
            if module.startswith("dds_core.infrastructure") and rel not in _WEB_INFRA_ALLOWED:
                violations.append(f"{rel}: {module}")
    assert not violations, f"Infrastructure разрешён только в lifespan/bootstrap: {violations}"


def test_web_has_no_direct_sqlite() -> None:
    violations: list[str] = []
    for path in (ROOT / "dds_web").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        if "sqlite3" in _imports(path):
            violations.append(str(path.relative_to(ROOT)))
    assert not violations, f"sqlite3 в web-слое: {violations}"


def test_domain_does_not_import_upper_layers() -> None:
    forbidden = ("dds_core.application", "dds_core.infrastructure", "dds_web")
    violations: list[str] = []
    for path in (ROOT / "dds_core" / "domain").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        for module in _imports(path):
            if module.startswith(forbidden):
                violations.append(f"{path.relative_to(ROOT)}: {module}")
    assert not violations, f"domain импортирует верхние слои: {violations}"


def test_application_has_no_direct_sqlite() -> None:
    violations: list[str] = []
    for path in (ROOT / "dds_core" / "application").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        if "sqlite3" in _imports(path):
            violations.append(str(path.relative_to(ROOT)))
    assert not violations, (
        f"Application не должен импортировать sqlite3; используйте доменные ошибки: {violations}"
    )


def test_models_import_event_bus_contract_directly() -> None:
    source = (Path(__file__).resolve().parents[1] / "dds_core" / "domain" / "models.py").read_text(
        encoding="utf-8"
    )
    assert "from .event_bus import IEventBus" in source
    assert "from .interfaces import IEventBus" not in source


def _sql_literal_files() -> set[str]:
    found: set[str] = set()
    for path in APPLICATION.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and _SQL_LITERAL_RE.match(node.value)
            ):
                found.add(path.relative_to(APPLICATION).as_posix())
                break
    return found


def test_no_new_sql_literals_in_application() -> None:
    unexpected = _sql_literal_files() - _LEGACY_SQL_ALLOWLIST
    assert not unexpected, f"SQL-литералы в application вне legacy-allowlist: {sorted(unexpected)}"


def test_module_size_budgets_do_not_grow() -> None:
    budgets = {
        "dds_web/routers/system.py": 300,
        "dds_web/routers/settings.py": 250,
        "dds_web/routers/logs.py": 250,
        "dds_web/routers/imports.py": 350,
        "dds_web/bootstrap/supervisor.py": 550,
        "dds_web/bootstrap/supervisor_http.py": 502,  # security headers helper call
        "dds_web/bootstrap/supervisor_maintenance.py": 550,
        "dds_core/application/scan/scan_pipeline.py": 900,
        "dds_core/application/scan/scan_pipeline_phases.py": 300,
        "dds_core/application/scan/scan_orchestrator.py": 1300,
        "dds_core/application/scan/scan_status_service.py": 300,
        "dds_core/infrastructure/event_bus.py": 650,
        "dds_core/infrastructure/logging_subscriber.py": 710,
        "dds_web/bootstrap/startup.py": 500,
        "dds_web/bootstrap/shutdown.py": 300,
        "dds_web/bootstrap/scan_worker.py": 300,
        "dds_web/bootstrap/scan_worker_supervisor.py": 200,
        "dds_web/bootstrap/resource_stack.py": 100,
        "dds_web/bootstrap/background_registry.py": 100,
        "dds_web/routers/scan.py": 900,
        "dds_web/security.py": 500,
        "dds_core/infrastructure/database.py": 2218,
        "dds_core/infrastructure/sqlite_tag_repository.py": 1292,
        "dds_core/domain/models.py": 1135,
        "dds_core/domain/events.py": 1100,
        "dds_core/domain/config.py": 939,
        "dds_web/auth_service.py": 851,  # get_user_role gate for auto-login
        "dds_web/routers/document_pages.py": 608,
        "dds_web/routers/document_preview.py": 539,
        "dds_web/pages.py": 808,  # vector viewport feature flag
        "dds_web/context.py": 521,
        "dds_web/bootstrap/components.py": 545,
        "dds_core/infrastructure/fts5_search_backend.py": 804,
        "dds_core/infrastructure/process_task_runner.py": 825,
        "dds_core/infrastructure/sqlite_adapter.py": 823,  # WAL checkpoint on close
        "dds_core/domain/dwg_scene.py": 915,  # color_gray alignment helper
    }
    violations = []
    for relative, budget in budgets.items():
        lines = len((ROOT / relative).read_text(encoding="utf-8").splitlines())
        if lines > budget:
            violations.append(f"{relative}: {lines} > {budget}")
    assert not violations, violations


def test_startup_uses_background_task_registry() -> None:
    source = (ROOT / "dds_web" / "bootstrap" / "startup.py").read_text(encoding="utf-8")
    assert "asyncio.create_task" not in source
    assert "BackgroundTaskRegistry" in source


_WRAPPER_MARKERS = (
    '"""Compatibility wrapper',
    "Compatibility re-export",
    "Deprecated compatibility import",
)


def _compat_wrapper_files() -> list[Path]:
    wrappers: list[Path] = []
    for path in (ROOT / "dds_core").rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        head = path.read_text(encoding="utf-8")[:300]
        if any(marker in head for marker in _WRAPPER_MARKERS):
            wrappers.append(path)
    return wrappers


def test_compatibility_wrapper_budget_does_not_grow() -> None:
    """Do not add new import-star compatibility modules."""
    wrappers = [str(path.relative_to(ROOT)) for path in _compat_wrapper_files()]
    assert not wrappers, wrappers


def test_production_does_not_import_compatibility_wrappers() -> None:
    wrappers: set[str] = set()
    wrapper_files: set[Path] = set(_compat_wrapper_files())
    for path in wrapper_files:
        wrappers.add(".".join(path.relative_to(ROOT).with_suffix("").parts))
    violations: list[str] = []
    for root in (ROOT / "dds_core", ROOT / "dds_web"):
        for path in root.rglob("*.py"):
            if "__pycache__" in path.parts or path in wrapper_files:
                continue
            rel = str(path.relative_to(ROOT))
            for module in _imports(path):
                if module in wrappers:
                    violations.append(f"{rel}: {module}")
    assert not violations, (
        f"Production imports compatibility wrappers; use canonical package paths: {violations}"
    )


_LOCAL_PROTOCOL_WHITELIST = {
    "dds_core/application/scan/scan_pipeline_ports.py:ScanPipelinePorts",
    "dds_core/infrastructure/archive_readers.py:ArchiveReader",
    "dds_web/auth_service.py:AuthServiceProtocol",
    "dds_web/context.py:RbDocCardImporterProtocol",
    "dds_web/context.py:_EventBusContext",
    "dds_web/routers/system.py:_EventBusWithStats",
}


def test_protocols_declared_in_domain_or_whitelisted() -> None:
    """New cross-layer ports must live in domain; local ports are explicit."""
    violations: list[str] = []
    for root in (ROOT / "dds_core", ROOT / "dds_web"):
        for path in root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            rel = str(path.relative_to(ROOT))
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                if not any("Protocol" in ast.unparse(base) for base in node.bases):
                    continue
                if rel.startswith("dds_core/domain/"):
                    continue
                key = f"{rel}:{node.name}"
                if key not in _LOCAL_PROTOCOL_WHITELIST:
                    violations.append(key)
    assert not violations, (
        "Protocol outside domain/ports must be explicit; add to whitelist with rationale: "
        f"{violations}"
    )


def test_dynamic_type_and_getattr_budget_does_not_grow() -> None:
    """Guard the audit baseline for Any/getattr/type-ignore debt."""
    any_refs = 0
    getattr_calls = 0
    type_ignores = 0
    for root in (ROOT / "dds_core", ROOT / "dds_web"):
        for path in root.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id == "Any":
                    any_refs += 1
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "getattr"
                ):
                    getattr_calls += 1
            type_ignores += sum("type: ignore" in line for line in text.splitlines())
    assert any_refs <= 446, any_refs
    assert getattr_calls <= 161, getattr_calls
    assert type_ignores <= 8, type_ignores
