"""SQLite-репозиторий состояния сканирования и индексных снимков."""

from __future__ import annotations

from ..domain.document_card_records import IndexedHashRecord
from ..domain.interfaces import IDatabase
from ..domain.models import DocumentInfo
from ..domain.scan_state_machine import validate_scan_transition
from ..domain.scan_state_records import ScanMetaRecord, ScanMetricsRecord, ScanStateRecord


class SqliteScanStateRepository:
    def __init__(self, db: IDatabase) -> None:
        self._db = db

    def indexed_documents(self) -> list[DocumentInfo]:
        rows = self._db.execute(
            "SELECT doc_id, file_path, file_hash, file_size, "
            "page_count, indexed_at, last_modified FROM documents"
        )
        return [
            DocumentInfo(
                doc_id=str(row[0]),
                file_path=str(row[1]),
                file_hash=str(row[2]),
                file_size=int(row[3]),
                page_count=int(row[4]),
                indexed_at=str(row[5]),
                last_modified=str(row[6]),
            )
            for row in rows
        ]

    def last_scan_state(self) -> ScanStateRecord | None:
        rows = self._db.execute(
            "SELECT scan_id, phase, status, total_files, processed_files, "
            "current_file, errors FROM scan_state "
            "ORDER BY scan_id DESC LIMIT 1"
        )
        return ScanStateRecord(*rows[0]) if rows else None

    def last_scan_state_for_phase(self, phase: str) -> ScanStateRecord | None:
        rows = self._db.execute(
            "SELECT scan_id, phase, status, total_files, processed_files, "
            "current_file, errors FROM scan_state WHERE phase = ? "
            "ORDER BY scan_id DESC LIMIT 1",
            (phase,),
        )
        return ScanStateRecord(*rows[0]) if rows else None

    def last_scan_metrics(self, scan_id: int) -> ScanMetricsRecord | None:
        rows = self._db.execute(
            "SELECT indexed_files, duplicate_files, skipped_files, "
            "errors, duration_ms FROM scan_metrics "
            "WHERE scan_id = ? AND stage = 'total' "
            "ORDER BY metric_id DESC LIMIT 1",
            (scan_id,),
        )
        return ScanMetricsRecord(*rows[0]) if rows else None

    def interrupt_running(self, completed_at: str) -> None:
        self._db.execute_write(
            "UPDATE scan_state SET status = ?, completed_at = ? WHERE status = ?",
            ("interrupted", completed_at, "running"),
        )

    def interrupt_stale_running(self, completed_at: str, stale_before: str) -> int:
        """Interrupts only scans whose owner heartbeat is older than cutoff."""
        before = self._db.execute(
            "SELECT count(*) FROM scan_state WHERE status = 'running' "
            "AND COALESCE(NULLIF(heartbeat_at, ''), started_at) < ?",
            (stale_before,),
        )
        count = int(before[0][0]) if before else 0
        self._db.execute_write(
            "UPDATE scan_state SET status = 'interrupted', completed_at = ? "
            "WHERE status = 'running' "
            "AND COALESCE(NULLIF(heartbeat_at, ''), started_at) < ?",
            (completed_at, stale_before),
        )
        return count

    def last_scan_meta(self) -> ScanMetaRecord | None:
        rows = self._db.execute(
            "SELECT scan_id, status, owner_id, heartbeat_at, cancel_requested, "
            "started_at FROM scan_state ORDER BY scan_id DESC LIMIT 1"
        )
        return ScanMetaRecord(*rows[0]) if rows else None

    def set_total_files(self, scan_id: int, total_files: int) -> None:
        """Persist the number of files discovered for a scan."""
        self._db.execute_write(
            "UPDATE scan_state SET total_files = ? WHERE scan_id = ?",
            (max(0, int(total_files)), scan_id),
        )

    def touch_scan(self, scan_id: int, heartbeat_at: str) -> None:
        self._db.execute_write(
            "UPDATE scan_state SET heartbeat_at = ?, state_version = state_version + 1 "
            "WHERE scan_id = ? AND status = 'running'",
            (heartbeat_at, scan_id),
        )

    def request_cancel(self, scan_id: int) -> None:
        self._db.execute_write(
            "UPDATE scan_state SET cancel_requested = 1 WHERE scan_id = ? AND status = 'running'",
            (scan_id,),
        )

    def indexed_hash_rows(self) -> list[IndexedHashRecord]:
        return [
            IndexedHashRecord(*row)
            for row in self._db.execute(
                "SELECT file_path, file_hash, cached_size, cached_mtime FROM documents"
            )
        ]

    def has_documents(self) -> bool:
        return bool(self._db.execute("SELECT 1 FROM documents LIMIT 1"))

    def document_count(self) -> int:
        rows = self._db.execute("SELECT COUNT(*) FROM documents")
        return int(rows[0][0]) if rows else 0

    def create_scan(self, phase: str, started_at: str, owner_id: str = "") -> int:
        return self._db.execute_write_returning_id(
            "INSERT INTO scan_state "
            "(phase, status, started_at, completed_at, total_files, "
            " processed_files, current_file, errors, owner_id, heartbeat_at) "
            "VALUES (?, ?, ?, '', 0, 0, '', 0, ?, ?)",
            (phase, "running", started_at, owner_id, started_at),
        )

    def complete_scan(
        self,
        scan_id: int,
        status: str,
        completed_at: str,
        total_files: int,
        processed_files: int,
        current_file: str,
        errors: int,
    ) -> None:
        current = self._db.execute("SELECT status FROM scan_state WHERE scan_id = ?", (scan_id,))
        terminal = {"completed", "completed_with_errors", "interrupted", "error"}
        if current:
            current_status = str(current[0][0])
            # A stale-recovery worker may have already marked the row
            # terminal.  A late finalizer must not overwrite it; an
            # idempotent terminal re-write is allowed, but a terminal
            # row still cannot be restarted.
            if current_status in terminal and status in terminal:
                return
            validate_scan_transition(current_status, status)
        self._db.execute_write(
            "UPDATE scan_state SET "
            "status = ?, completed_at = ?, total_files = ?, "
            "processed_files = ?, current_file = ?, errors = ?, "
            "state_version = state_version + 1 "
            "WHERE scan_id = ? AND status = 'running'",
            (
                status,
                completed_at,
                total_files,
                processed_files,
                current_file,
                errors,
                scan_id,
            ),
        )
