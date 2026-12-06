"""Runtime directory naming policy for DDS installations."""

from __future__ import annotations

from pathlib import Path

REQUIRED_RUNTIME_DIRS = ("dds_assets", "dds_tools", "dds_base", "dds_logs")
LEGACY_RUNTIME_DIRS = ("assets", "tools")


def migrate_legacy_layout(root: str | Path) -> list[str]:
    """Rename legacy assets/tools to dds_* when the target is absent."""
    base = Path(root)
    migrated: list[str] = []
    for legacy, replacement in (("assets", "dds_assets"), ("tools", "dds_tools")):
        source = base / legacy
        target = base / replacement
        if source.is_dir() and not target.exists():
            source.rename(target)
            migrated.append(f"{legacy}->{replacement}")
    return migrated


def runtime_layout_errors(root: str | Path) -> list[str]:
    """Return naming/presence errors for the runtime root."""
    base = Path(root)
    errors: list[str] = []
    for legacy in LEGACY_RUNTIME_DIRS:
        if (base / legacy).exists():
            replacement = "dds_assets" if legacy == "assets" else "dds_tools"
            errors.append(f"legacy directory '{legacy}' must be renamed to '{replacement}'")
    for required in REQUIRED_RUNTIME_DIRS:
        if not (base / required).is_dir():
            errors.append(f"required runtime directory is missing: {required}")
    return errors
