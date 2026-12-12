"""Small adapter for the scan admin/status facade."""

from __future__ import annotations

from typing import Any


def scan_admin(orchestrator: object) -> Any:
    """Return the admin facade, falling back to a test double."""
    return getattr(orchestrator, "admin", orchestrator)
