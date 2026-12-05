"""Idempotency and lease recovery for the scan command queue."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from dds_core.infrastructure.sqlite_scan_command_store import SqliteScanCommandStore


def test_start_is_coalesced_and_idempotent(tmp_path: Path) -> None:
    store = SqliteScanCommandStore(tmp_path / "commands.sqlite")
    try:
        first = store.enqueue("start")
        assert store.enqueue("start") == first
        # A new idempotency key cannot start a second concurrent scan.
        assert store.enqueue("start", "request-42") == first
        store.complete(first, status="done")
        second = store.enqueue("start")
        assert second != first
        assert store.enqueue("start", "request-42") == second
    finally:
        store.close()


def test_claimed_command_is_reclaimed_after_lease(tmp_path: Path) -> None:
    store = SqliteScanCommandStore(tmp_path / "commands.sqlite")
    try:
        command_id = store.enqueue("start")
        claimed = store.claim_next("worker-a", lease_seconds=60)
        assert claimed == {"id": command_id, "action": "start"}
        # A live worker must not claim the same command twice.
        assert store.claim_next("worker-b", lease_seconds=60) is None
        # Simulate crash: expire the lease, then another worker reclaims it.
        with sqlite3.connect(tmp_path / "commands.sqlite") as raw:
            raw.execute("UPDATE scan_commands SET lease_expires_at=0 WHERE id=?", (command_id,))
        reclaimed = store.claim_next("worker-c", lease_seconds=60)
        assert reclaimed == {"id": command_id, "action": "start"}
    finally:
        store.close()


def test_cancel_is_coalesced_but_not_mixed_with_start(tmp_path: Path) -> None:
    store = SqliteScanCommandStore(tmp_path / "commands.sqlite")
    try:
        start_id = store.enqueue("start")
        cancel_id = store.enqueue("cancel")
        assert store.enqueue("cancel") == cancel_id
        assert store.enqueue("start") == start_id
    finally:
        store.close()


def test_lease_can_be_extended_only_by_owner(tmp_path: Path) -> None:
    store = SqliteScanCommandStore(tmp_path / "commands.sqlite")
    try:
        command_id = store.enqueue("start")
        assert store.claim_next("worker-a", lease_seconds=60) is not None
        assert store.extend_lease(command_id, "worker-a", lease_seconds=120) is True
        assert store.extend_lease(command_id, "worker-b", lease_seconds=120) is False
    finally:
        store.close()
