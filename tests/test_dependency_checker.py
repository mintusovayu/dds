"""Проверки версий и порядка загрузки модулей."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from dds_core.application.dependency_checker import DependencyChecker
from dds_core.domain.models import ModuleDependency, ModuleManifest, ScanPhase


def _manifest(
    name: str,
    *,
    version: str = "1.0",
    api: str = "1",
    core: str = ">=1.0",
    deps: list[tuple[str, str]] | None = None,
    libs: list[str] | None = None,
) -> ModuleManifest:
    return ModuleManifest(
        module_name=name,
        version=version,
        api_version=api,
        entry_point=f"{name}.Module",
        scan_phase=ScanPhase.SECONDARY,
        dds_core_version=core,
        external_libraries=list(libs or []),
        other_modules=[
            ModuleDependency(module_name=dep, api_version=api_version)
            for dep, api_version in (deps or [])
        ],
    )


@pytest.fixture
def checker() -> DependencyChecker:
    return DependencyChecker(SimpleNamespace(), "1.5.0")


@pytest.mark.parametrize(
    ("version", "constraint", "expected"),
    [
        ("1.5.0", ">=1.0,<2.0", True),
        ("2.0.0", ">=1.0,<2.0", False),
        ("1.5.0", "==1.5.0", True),
        ("1.5.0", "!=1.5.0", False),
        ("1.5.0", "<1.5.1", True),
        ("1.5.0", ">1.5.0", False),
        ("1.5.0", "", True),
    ],
)
def test_core_version_constraints(
    checker: DependencyChecker, version: str, constraint: str, expected: bool
) -> None:
    assert checker._check_version_constraint(version, constraint) is expected


def test_external_library_detection(checker: DependencyChecker) -> None:
    assert checker.check_external_libraries(["sys", "json"]) == []
    assert checker.check_external_libraries(["__dds_missing_lib__"]) == ["__dds_missing_lib__"]


def test_missing_module_dependency(checker: DependencyChecker) -> None:
    manifests = [_manifest("a", deps=[("b", ">=1")])]
    assert checker.check_module_dependencies(manifests) == ["a -> b"]


def test_api_version_incompatibility(checker: DependencyChecker) -> None:
    manifests = [
        _manifest("a", deps=[("b", ">=2")]),
        _manifest("b", api="1"),
    ]
    assert len(checker.check_api_version_compatibility(manifests)) == 1


def test_load_order_is_topological(checker: DependencyChecker) -> None:
    manifests = [
        _manifest("a", deps=[("b", ">=1")]),
        _manifest("b"),
        _manifest("c"),
    ]
    ordered = checker.resolve_load_order(manifests)
    names = [m.module_name for m in ordered]
    assert names.index("b") < names.index("a")
    assert set(names) == {"a", "b", "c"}


def test_cycle_is_reported(checker: DependencyChecker) -> None:
    manifests = [
        _manifest("a", deps=[("b", ">=1")]),
        _manifest("b", deps=[("a", ">=1")]),
    ]
    with pytest.raises(ValueError, match="цикл"):
        checker.resolve_load_order(manifests)


def test_validate_all_reports_errors(checker: DependencyChecker) -> None:
    manifests = [_manifest("a", core=">=9", libs=["__missing__"])]
    ordered, errors = checker.validate_all(manifests)
    assert ordered == []
    assert any(">=9" in error for error in errors)
