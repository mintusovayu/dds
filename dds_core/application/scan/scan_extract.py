"""Построение плана индексации в subprocess."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ...domain import config
from ...domain.event_bus import IEventBus
from ...domain.index_plan import DocumentIndexPlan, IndexPlanResult
from ...domain.models import ScanErrorCode
from ...domain.scanning import IProcessTaskRunner
from ..timeout_guard import run_with_timeout


@dataclass(frozen=True)
class PlanBuildOutcome:
    plan: DocumentIndexPlan | None
    error_code: ScanErrorCode | None
    error_message: str
    error_type: str
    page_errors: tuple
    process_overhead_ms: float | None = None
    timed_out: bool = False
    has_annotations: bool = False
    annotation_count: int = 0


class ExtractPlanProcessor:
    """Строит один план индексации, не трогая progress/buffer."""

    def __init__(
        self,
        process_runner: IProcessTaskRunner,
        index_plan_worker: Callable[..., Any],
        event_bus: IEventBus,
    ) -> None:
        self._process_runner = process_runner
        self._index_plan_worker = index_plan_worker
        self._event_bus = event_bus

    async def build(
        self,
        *,
        doc_id: str,
        relative_path: str,
        file_hash: str,
        file_size: int,
        last_modified: str,
        abs_file_path: str,
        file_bytes: bytes | None,
    ) -> PlanBuildOutcome:
        worker_args = [
            doc_id,
            relative_path,
            file_hash,
            file_size,
            last_modified,
            abs_file_path,
        ]
        if file_bytes is not None:
            worker_args.append(file_bytes)
        process_started = time.monotonic()
        try:
            raw_result = await run_with_timeout(
                self._process_runner.run(
                    self._index_plan_worker,
                    *worker_args,
                    timeout=config.OPERATION_TIMEOUTS["scan.extract"],
                ),
                operation="scan.extract",
                event_bus=self._event_bus,
                context=relative_path,
                recovery_action="Файл помечен как ошибочный.",
            )
        except TimeoutError:
            return PlanBuildOutcome(
                plan=None,
                error_code=ScanErrorCode.TIMEOUT,
                error_message="Превышен таймаут извлечения",
                error_type="TimeoutError",
                page_errors=(),
                timed_out=True,
            )
        except Exception as e:
            return PlanBuildOutcome(
                plan=None,
                error_code=None,
                error_message=str(e),
                error_type=type(e).__name__,
                page_errors=(),
            )

        process_wall_ms = (time.monotonic() - process_started) * 1000
        if isinstance(raw_result, IndexPlanResult):
            overhead = (
                max(0.0, process_wall_ms - raw_result.worker_ms)
                if raw_result.worker_ms > 0
                else None
            )
            return PlanBuildOutcome(
                plan=raw_result.plan,
                error_code=raw_result.error_code,
                error_message=raw_result.message,
                error_type="",
                page_errors=raw_result.page_errors,
                process_overhead_ms=overhead,
                has_annotations=raw_result.has_annotations,
                annotation_count=raw_result.annotation_count,
            )
        return PlanBuildOutcome(
            plan=raw_result,
            error_code=None,
            error_message="",
            error_type="",
            page_errors=(),
        )
