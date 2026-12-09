"""Транзакционная batch-запись планов индексации."""

from __future__ import annotations

import asyncio
import time
from concurrent.futures import Executor
from dataclasses import dataclass

from ...domain import config
from ...domain.documents import ITextIndexer
from ...domain.index_plan import DocumentIndexPlan
from ...domain.index_writer import IndexWriteError
from ..async_utils import run_blocking_in_executor


@dataclass(frozen=True)
class BatchWriteOutcome:
    success: int
    failed: int
    duration_ms: float
    lost: bool = False
    error: str = ""


class ScanBatchWriter:
    """Пишет пачку планов с одним повтором при timeout."""

    def __init__(
        self,
        indexer: ITextIndexer,
        executor: Executor | None,
    ) -> None:
        self._indexer = indexer
        self._scan_executor = executor
        self._pending: set[asyncio.Future] = set()

    async def drain(self, timeout: float = 30.0) -> None:
        """Waits for all index writes that are still running.

        ``asyncio.wait_for`` may time out while the executor thread keeps
        writing; the future remains in ``_pending`` and must be awaited
        before the DB is closed or the next scan starts.
        """
        if not self._pending:
            return
        pending = list(self._pending)
        try:
            await asyncio.wait_for(
                asyncio.gather(*pending, return_exceptions=True),
                timeout=timeout,
            )
        except TimeoutError:
            # Keep futures tracked; the caller must not start another
            # writer or close the DB while they are alive.
            raise

    async def write(self, plans: list[DocumentIndexPlan]) -> BatchWriteOutcome:
        if not plans:
            return BatchWriteOutcome(0, 0, 0.0)
        started = time.monotonic()

        async def _write_once() -> tuple[int, int]:
            future = asyncio.ensure_future(
                run_blocking_in_executor(
                    self._scan_executor,
                    self._indexer.write_index_plans,
                    list(plans),
                )
            )
            self._pending.add(future)
            future.add_done_callback(self._pending.discard)
            return await asyncio.wait_for(
                future,
                timeout=config.OPERATION_TIMEOUTS["scan.db_write_batch"],
            )

        try:
            success, failed = await _write_once()
        except TimeoutError:
            # Первый поток мог завершиться успешно; запись идемпотентна.
            try:
                success, failed = await _write_once()
            except (TimeoutError, IndexWriteError) as e:
                return BatchWriteOutcome(
                    success=0,
                    failed=len(plans),
                    duration_ms=(time.monotonic() - started) * 1000,
                    lost=True,
                    error=f"{type(e).__name__}: {e}",
                )
        except (IndexWriteError, RuntimeError) as e:
            return BatchWriteOutcome(
                success=0,
                failed=len(plans),
                duration_ms=(time.monotonic() - started) * 1000,
                lost=True,
                error=f"{type(e).__name__}: {e}",
            )
        return BatchWriteOutcome(
            success=success,
            failed=failed,
            duration_ms=(time.monotonic() - started) * 1000,
        )
