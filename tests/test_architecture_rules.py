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
    "scan_directory.py",
}

_SQL_LITERAL_RE = re.compile(
    r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE|DROP|ALTER)\b", re.I
)


def _sql_files() -> set[str]:
    found: set[str] = set()
    for path in APPLICATION.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in _SQL_CALLS
            ):
                found.add(path.name)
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
    source = (
        Path(__file__).resolve().parents[1]
        / "dds_core"
        / "domain"
        / "models.py"
    ).read_text(encoding="utf-8")
    assert "from .event_bus import IEventBus" in source
    assert "from .interfaces import IEventBus" not in source


def _sql_literal_files() -> set[str]:
    found: set[str] = set()
    for path in APPLICATION.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and _SQL_LITERAL_RE.match(node.value)
            ):
                found.add(path.name)
                break
    return found


def test_no_new_sql_literals_in_application() -> None:
    unexpected = _sql_literal_files() - _LEGACY_SQL_ALLOWLIST
    assert not unexpected, (
        f"SQL-литералы в application вне legacy-allowlist: {sorted(unexpected)}"
    )


def test_module_size_budgets_do_not_grow() -> None:
    budgets = {
        "dds_web/routers/system.py": 300,
        "dds_web/routers/settings.py": 250,
        "dds_web/routers/logs.py": 250,
        "dds_web/routers/imports.py": 350,
        "dds_web/bootstrap/supervisor.py": 500,
        "dds_web/bootstrap/supervisor_http.py": 500,
        "dds_web/bootstrap/supervisor_maintenance.py": 550,
        "dds_core/application/scan/scan_pipeline.py": 900,
        "dds_core/application/scan/scan_pipeline_phases.py": 300,
        "dds_core/application/scan/scan_orchestrator.py": 1300,
        "dds_core/application/scan/scan_status_service.py": 300,
        "dds_core/infrastructure/event_bus.py": 650,
        "dds_core/infrastructure/logging_subscriber.py": 700,
        "dds_web/bootstrap/startup.py": 500,
        "dds_web/bootstrap/shutdown.py": 300,
        "dds_web/bootstrap/scan_worker.py": 300,
        "dds_web/bootstrap/scan_worker_supervisor.py": 200,
        "dds_web/bootstrap/resource_stack.py": 100,
        "dds_web/bootstrap/background_registry.py": 100,
        "dds_web/routers/scan.py": 900,
        "dds_web/security.py": 500,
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
