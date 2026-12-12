"""A cancelled scan must not delete documents during finalization."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from dds_core.application.scan.scan_finalization import ScanFinalizationService
from dds_core.domain.models import ScanProgress, ScanStatus


def test_remove_missing_documents_skips_on_cancel() -> None:
    calls: list[list[str]] = []
    service = ScanFinalizationService(
        event_bus=SimpleNamespace(publish=lambda _event: None),
        scan_executor=None,
        indexer=SimpleNamespace(
            remove_missing_documents=lambda paths: calls.append(list(paths)) or (0, 0)
        ),
        cancel_requested=lambda: True,
    )
    progress = ScanProgress(status=ScanStatus.COMPLETED, total_files=1, processed_files=1)

    asyncio.run(
        service.remove_missing_documents(
            SimpleNamespace(scanned_paths=["present.pdf"]),
            progress,
        )
    )

    assert calls == []
    assert progress.status == ScanStatus.INTERRUPTED
    assert progress.stage == "cancelled"
