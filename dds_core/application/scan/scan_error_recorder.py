"""Best-effort запись ошибок сканирования."""

from __future__ import annotations

import logging
from concurrent.futures import Executor

from ...domain.interfaces import IScanErrorRepository
from ...domain.models import ScanError, ScanErrorCode
from ..async_utils import run_blocking_in_executor


class ScanErrorRecorder:
    """Записывает ошибки сканирования, не прерывая скан."""

    def __init__(
        self,
        repository: IScanErrorRepository | None,
        executor: Executor | None,
    ) -> None:
        self._repository = repository
        self._scan_executor = executor
        self._logger = logging.getLogger("dds.scan_pipeline")

    async def record_many(self, errors: list[ScanError]) -> None:
        repository = self._repository
        if repository is None or not errors:
            return
        try:
            await run_blocking_in_executor(
                self._scan_executor,
                repository.record_many,
                errors,
            )
        except Exception as e:
            self._logger.warning(
                "Не удалось записать %d ошибок сканирования: %s",
                len(errors),
                e,
            )

    async def record_one(
        self,
        scan_id: int,
        file_path: str,
        stage: str,
        error_code: ScanErrorCode,
        message: str = "",
        doc_id: str | None = None,
        *,
        page_number: int | None = None,
        error_type: str = "",
        attempt: int = 1,
        duration_ms: float = 0.0,
        file_size: int = 0,
    ) -> None:
        await self.record_many(
            [
                ScanError(
                    scan_id=scan_id,
                    file_path=file_path,
                    stage=stage,
                    error_code=error_code,
                    message=message,
                    doc_id=doc_id,
                    page_number=page_number,
                    error_type=error_type,
                    attempt=attempt,
                    duration_ms=duration_ms,
                    file_size=file_size,
                )
            ]
        )
