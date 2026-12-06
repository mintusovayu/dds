"""Read-pool acquisition must not block forever."""

from __future__ import annotations

import pytest
from dds_core.infrastructure.connection_factory import create_sqlite_connection
from dds_core.infrastructure.connection_pool import (
    ConnectionPool,
    ConnectionPoolTimeoutError,
)


def test_pool_times_out_when_exhausted() -> None:
    pool = ConnectionPool(
        ":memory:",
        size=1,
        connection_factory=create_sqlite_connection,
        acquire_timeout=0.05,
    )
    try:
        first = pool.acquire_read()
        with pytest.raises(ConnectionPoolTimeoutError):
            pool.acquire_read()
        pool.release_read(first)
        second = pool.acquire_read()
        assert second is not None
        pool.release_read(second)
        stats = pool.stats()
        assert stats["timeouts_total"] == 1
        assert stats["acquired_total"] == 2
    finally:
        pool.close_all()


def test_pool_rejects_invalid_timeout() -> None:
    with pytest.raises(ValueError, match="acquire_timeout"):
        ConnectionPool(":memory:", size=1, acquire_timeout=0)
