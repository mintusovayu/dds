"""Writer-drain barrier for timed-out index writes."""

from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

from dds_core.application.scan.scan_batch_writer import ScanBatchWriter
from dds_core.domain.index_plan import DocumentIndexPlan


def test_drain_waits_for_running_write() -> None:
    started = threading.Event()

    class _Indexer:
        def write_index_plans(self, plans):
            started.set()
            threading.Event().wait(0.05)
            return len(plans), 0

    plan = DocumentIndexPlan(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=1,
        page_count=1,
        last_modified="",
        indexed_at="",
        pages=(),
    )

    async def scenario() -> None:
        executor = ThreadPoolExecutor(max_workers=1)
        writer = ScanBatchWriter(_Indexer(), executor)  # type: ignore[arg-type]
        try:
            task = asyncio.create_task(writer.write([plan]))
            await asyncio.to_thread(started.wait, 1.0)
            await writer.drain(timeout=2.0)
            result = await task
            assert result.success == 1
            assert not writer._pending
        finally:
            executor.shutdown(wait=True)

    asyncio.run(scenario())
