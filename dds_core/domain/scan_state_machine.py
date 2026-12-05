"""Explicit transition matrix for scan_state.status."""

from __future__ import annotations

from .models import ScanStatus


class InvalidScanTransitionError(ValueError):
    """Raised when a scan tries to move to an illegal terminal state."""


_ALLOWED: dict[ScanStatus, frozenset[ScanStatus]] = {
    ScanStatus.IDLE: frozenset({ScanStatus.RUNNING}),
    ScanStatus.RUNNING: frozenset(
        {
            ScanStatus.COMPLETED,
            ScanStatus.COMPLETED_WITH_ERRORS,
            ScanStatus.INTERRUPTED,
            ScanStatus.ERROR,
        }
    ),
    ScanStatus.COMPLETED: frozenset(),
    ScanStatus.COMPLETED_WITH_ERRORS: frozenset(),
    ScanStatus.INTERRUPTED: frozenset(),
    ScanStatus.ERROR: frozenset(),
}


def validate_scan_transition(current: str | ScanStatus, target: str | ScanStatus) -> None:
    """Validates a status transition; idempotent same-status is allowed."""
    try:
        source = current if isinstance(current, ScanStatus) else ScanStatus(str(current))
        destination = target if isinstance(target, ScanStatus) else ScanStatus(str(target))
    except ValueError as exc:
        raise InvalidScanTransitionError(f"unknown scan status: {current} -> {target}") from exc
    if source == destination:
        return
    if destination not in _ALLOWED[source]:
        raise InvalidScanTransitionError(f"illegal scan transition: {source.value} -> {destination.value}")


def allowed_transitions() -> dict[str, frozenset[str]]:
    """Returns the public transition matrix for docs/tests."""
    return {source.value: frozenset(item.value for item in targets) for source, targets in _ALLOWED.items()}
