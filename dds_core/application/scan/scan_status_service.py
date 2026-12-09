"""Чтение статуса сканирования и сброс зависших записей."""

from __future__ import annotations

from ...domain.models import ScanPhase, ScanProgress, ScanStatus
from ...domain.repositories import IScanStateRepository
from ...domain.scan_event_store import IScanEventStore
from .scan_pipeline import ScanPipeline


class ScanStatusService:
    """Разрешает текущий/последний статус без доступа к БД из web."""

    def __init__(
        self,
        scan_state_repository: IScanStateRepository,
        scan_event_store: IScanEventStore | None = None,
    ) -> None:
        self._scan_state_repository = scan_state_repository
        self._scan_event_store = scan_event_store

    def set_event_store(self, store: IScanEventStore | None) -> None:
        """Подключает журнал событий для чтения прогресса queue-сканов."""
        self._scan_event_store = store

    def get_status(
        self,
        current_pipeline: ScanPipeline | None,
        last_progress: ScanProgress | None,
    ) -> ScanProgress:
        return self.resolve_status(current_pipeline, last_progress)[0]

    def resolve_status(
        self,
        current_pipeline: ScanPipeline | None,
        last_progress: ScanProgress | None,
    ) -> tuple[ScanProgress, str]:
        """Return progress plus the authoritative source name."""
        if current_pipeline is not None:
            return current_pipeline.get_progress(), "pipeline"

        # scan_state is authoritative. The event journal is only a
        # fallback for live progress of the same scan id.
        state = self._scan_state_repository.last_scan_state()
        if state is not None:
            state_progress = self._progress_from_state(state)
            if state_progress.status == ScanStatus.RUNNING:
                if not self._heartbeat_is_fresh():
                    state_progress.status = ScanStatus.INTERRUPTED
                    state_progress.stage = "stale"
                    return state_progress, "state"
                event_progress = self._progress_from_event_store(
                    expected_scan_id=int(state[0])
                )
                if event_progress is not None and event_progress.status in (
                    ScanStatus.RUNNING,
                    ScanStatus.COMPLETED,
                    ScanStatus.COMPLETED_WITH_ERRORS,
                    ScanStatus.INTERRUPTED,
                    ScanStatus.ERROR,
                ):
                    return event_progress, "state+events"
            return state_progress, "state"

        if last_progress is not None:
            return last_progress, "last_progress"
        event_progress = self._progress_from_event_store(None)
        if event_progress is not None:
            return event_progress, "events"
        return ScanProgress(status=ScanStatus.IDLE), "idle"

    def _progress_from_state(self, state: tuple) -> ScanProgress:
        scan_id = int(state[0])
        phase = ScanPhase(str(state[1]))
        status = ScanStatus(str(state[2]))
        total_files = int(state[3])
        processed_files = int(state[4])
        current_file = str(state[5])
        state_errors = int(state[6])
        detail_row = self._scan_state_repository.last_scan_metrics(scan_id)
        elapsed = float(detail_row[4]) / 1000.0 if detail_row is not None else 0.0
        indexed = int(detail_row[0]) if detail_row is not None else 0
        duplicates = int(detail_row[1]) if detail_row is not None else 0
        skipped = int(detail_row[2]) if detail_row is not None else 0
        errors = int(detail_row[3]) if detail_row is not None else state_errors
        return ScanProgress(
            phase=phase,
            status=status,
            total_files=total_files,
            processed_files=processed_files,
            current_file=current_file,
            indexed_files=indexed,
            duplicate_files=duplicates,
            skipped_files=skipped,
            error_files=errors,
            stage=(
                "done"
                if status in (ScanStatus.COMPLETED, ScanStatus.COMPLETED_WITH_ERRORS)
                else ""
            ),
            elapsed_seconds=elapsed,
            rate_files_per_second=(processed_files / elapsed if elapsed > 0 else 0.0),
        )

    def _heartbeat_is_fresh(self) -> bool:
        """Returns False for a running row whose owner stopped heartbeating."""
        meta = getattr(self._scan_state_repository, "last_scan_meta", None)
        if not callable(meta):
            return True
        row = meta()
        if not row or len(row) < 6:
            return True
        heartbeat = str(row[3] or row[5] or "")
        if not heartbeat:
            return False
        try:
            from datetime import UTC, datetime, timedelta

            stamp = datetime.fromisoformat(heartbeat)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=UTC)
            from ...domain import config

            return stamp >= datetime.now(UTC) - timedelta(
                seconds=config.SCAN_STALE_HEARTBEAT_SECONDS
            )
        except (TypeError, ValueError):
            return False

    def _progress_from_event_store(
        self, expected_scan_id: int | None = None
    ) -> ScanProgress | None:
        """Returns newest event progress, optionally restricted to scan id."""
        store = self._scan_event_store
        if store is None:
            return None
        try:
            max_id = store.max_id()
            if max_id <= 0:
                return None
            rows = store.fetch_after(max(0, max_id - 300), 300)
        except Exception:
            return None

        def _matches(payload: dict) -> bool:
            if expected_scan_id is None:
                return True
            raw = payload.get("scan_id")
            if raw is None:
                return False
            try:
                return int(raw) == expected_scan_id
            except (TypeError, ValueError):
                return False

        for _event_id, event_type, payload in reversed(rows):
            if not _matches(payload):
                continue
            if event_type == "scan.progress":
                try:
                    return ScanProgress(
                        phase=ScanPhase(str(payload.get("phase", "primary"))),
                        status=ScanStatus(str(payload.get("status", "running"))),
                        total_files=int(payload.get("total_files", 0)),
                        processed_files=int(payload.get("processed_files", 0)),
                        current_file=str(payload.get("current_file", "")),
                        indexed_files=int(payload.get("indexed_files", 0)),
                        duplicate_files=int(payload.get("duplicate_files", 0)),
                        skipped_files=int(payload.get("skipped_files", 0)),
                        error_files=int(payload.get("error_files", 0)),
                        stage=str(payload.get("stage", "")),
                        elapsed_seconds=float(payload.get("elapsed_seconds", 0.0)),
                        rate_files_per_second=float(payload.get("rate_files_per_second", 0.0)),
                        eta_seconds=(
                            float(payload["eta_seconds"])
                            if payload.get("eta_seconds") is not None
                            else None
                        ),
                    )
                except (TypeError, ValueError):
                    continue
            if event_type in {"scan.secondary.progress", "scan.secondary.completed"}:
                try:
                    status_value = (
                        "running"
                        if event_type.endswith("progress")
                        else str(payload.get("status", "completed"))
                    )
                    total = int(payload.get("total_documents", 0))
                    processed = int(payload.get("processed_documents", 0))
                    return ScanProgress(
                        phase=ScanPhase.SECONDARY,
                        status=ScanStatus(status_value),
                        total_files=total,
                        processed_files=processed,
                        stage=str(payload.get("stage", "")),
                        error_files=int(payload.get("errors", 0)),
                        elapsed_seconds=0.0,
                    )
                except (TypeError, ValueError):
                    continue
            if event_type == "scan.completed":
                try:
                    return ScanProgress(
                        phase=ScanPhase(str(payload.get("phase", "primary"))),
                        status=ScanStatus(str(payload.get("status", "completed"))),
                        total_files=int(payload.get("total_files", 0)),
                        processed_files=int(payload.get("processed_files", 0)),
                        indexed_files=int(payload.get("indexed_files", 0)),
                        duplicate_files=int(payload.get("duplicate_files", 0)),
                        skipped_files=int(payload.get("skipped_files", 0)),
                        error_files=int(payload.get("error_files", 0)),
                        elapsed_seconds=float(payload.get("elapsed_seconds", 0.0)),
                        rate_files_per_second=float(payload.get("rate_files_per_second", 0.0)),
                        eta_seconds=0.0,
                    )
                except (TypeError, ValueError):
                    continue
        return None

    def reset_stale(self) -> None:
        from datetime import UTC, datetime, timedelta

        from ...domain import config

        completed_at = datetime.now(UTC).isoformat()
        cutoff = (
            datetime.now(UTC)
            - timedelta(seconds=config.SCAN_STALE_HEARTBEAT_SECONDS)
        ).isoformat()
        stale = getattr(self._scan_state_repository, "interrupt_stale_running", None)
        if callable(stale):
            stale(completed_at, cutoff)
        else:
            self._scan_state_repository.interrupt_running(completed_at)
