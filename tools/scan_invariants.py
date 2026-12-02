"""Проверка инвариантов завершённого сканирования (reliability).

Используется после диагностического прогона и вручную:

    sqlite3 ...  # не требуется
    .venv/bin/python tools/scan_invariants.py --db dds.db

Проверки:

1. ``PRAGMA integrity_check`` и ``foreign_key_check``.
2. Схема не ниже v10.
3. Последний скан завершён (``completed``/``completed_with_errors``).
4. ``processed == total``.
5. ``indexed + duplicate + skipped + errors == total``.
6. Для полного скана (``skipped == 0``): документов == indexed.
7. Нет дубликатов ``file_hash`` и ``file_path`` среди документов.
8. ``text_index_fts`` и ``page_text`` содержат одинаковое число строк.
9. Число ``scan_errors`` не меньше документных ошибок из метрик.

Выход: 0 — все проверки прошли, 1 — есть нарушения.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class InvariantResult:
    """Результат одной проверки."""

    name: str
    ok: bool
    detail: str


def _check(name: str, ok: bool, detail: str) -> InvariantResult:
    return InvariantResult(name=name, ok=ok, detail=detail)


def verify_database(
    db_path: str | Path,
    scan_id: int | None = None,
) -> list[InvariantResult]:
    """Проверяет инварианты сканирования в БД.

    Args:
        db_path: Путь к SQLite-БД.
        scan_id: Идентификатор скана; ``None`` — последний.

    Returns:
        Список результатов проверок.
    """
    path = Path(db_path)
    if not path.is_file():
        return [_check("database_exists", False, f"нет файла: {path}")]

    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        results: list[InvariantResult] = []
        integrity = conn.execute("PRAGMA integrity_check").fetchone()
        results.append(
            _check(
                "integrity_check",
                integrity is not None and str(integrity[0]).lower() == "ok",
                str(integrity[0]) if integrity else "no result",
            )
        )
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        results.append(_check("foreign_key_check", not fk, f"violations={len(fk)}"))

        version_row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
        version = int(version_row[0]) if version_row and version_row[0] is not None else 0
        results.append(_check("schema_version", version >= 10, f"version={version}"))

        if scan_id is None:
            row = conn.execute("SELECT MAX(scan_id) FROM scan_state").fetchone()
            scan_id = int(row[0]) if row and row[0] is not None else None
        if not scan_id:
            results.append(_check("scan_exists", False, "нет завершённого скана"))
            return results

        state = conn.execute(
            "SELECT status, total_files, processed_files, errors FROM scan_state WHERE scan_id = ?",
            (scan_id,),
        ).fetchone()
        if state is None:
            results.append(_check("scan_exists", False, f"scan_id={scan_id}"))
            return results
        status, total, processed, state_errors = state
        results.append(
            _check(
                "scan_status",
                str(status) in {"completed", "completed_with_errors"},
                f"status={status}",
            )
        )
        results.append(
            _check("processed_total", int(processed) == int(total), f"{processed}/{total}")
        )

        metric = conn.execute(
            "SELECT indexed_files, duplicate_files, skipped_files, errors, "
            "processed_files, files "
            "FROM scan_metrics WHERE scan_id = ? AND stage = 'total'",
            (scan_id,),
        ).fetchone()
        if metric is None:
            results.append(_check("metrics_total", False, "нет total-метрики"))
            return results
        indexed, duplicate, skipped, metric_errors, metric_processed, metric_files = metric
        indexed_i = int(indexed)
        duplicate_i = int(duplicate)
        skipped_i = int(skipped)
        errors_i = int(metric_errors)
        results.append(
            _check(
                "metrics_processed",
                int(metric_processed) == int(total) and int(metric_files) == int(total),
                f"processed={metric_processed}, files={metric_files}, total={total}",
            )
        )
        accounted = indexed_i + duplicate_i + skipped_i + errors_i
        results.append(
            _check(
                "accounting",
                accounted == int(total),
                f"{indexed_i}+{duplicate_i}+{skipped_i}+{errors_i}={accounted}/{total}",
            )
        )

        docs = int(conn.execute("SELECT count(*) FROM documents").fetchone()[0])
        if skipped_i == 0:
            results.append(
                _check("documents_indexed", docs == indexed_i, f"docs={docs}, indexed={indexed_i}")
            )

        duplicate_hashes = int(
            conn.execute(
                "SELECT count(*) FROM ("
                "SELECT file_hash FROM documents GROUP BY file_hash HAVING count(*) > 1)"
            ).fetchone()[0]
        )
        results.append(
            _check("unique_hashes", duplicate_hashes == 0, f"duplicate_hashes={duplicate_hashes}")
        )
        duplicate_paths = int(
            conn.execute(
                "SELECT count(*) FROM ("
                "SELECT file_path FROM documents GROUP BY file_path HAVING count(*) > 1)"
            ).fetchone()[0]
        )
        results.append(
            _check("unique_paths", duplicate_paths == 0, f"duplicate_paths={duplicate_paths}")
        )

        page_rows = int(conn.execute("SELECT count(*) FROM page_text").fetchone()[0])
        fts_rows = int(conn.execute("SELECT count(*) FROM text_index_fts").fetchone()[0])
        results.append(
            _check(
                "fts_page_text_parity",
                fts_rows == page_rows,
                f"fts={fts_rows}, page_text={page_rows}",
            )
        )
        doc_rows = int(conn.execute("SELECT count(*) FROM documents").fetchone()[0])
        doc_fts_rows = int(
            conn.execute("SELECT count(*) FROM document_search_fts").fetchone()[0]
        )
        results.append(
            _check(
                "doc_fts_parity",
                doc_fts_rows == doc_rows,
                f"doc_fts={doc_fts_rows}, documents={doc_rows}",
            )
        )

        error_rows = int(
            conn.execute(
                "SELECT count(*) FROM scan_errors WHERE scan_id = ?",
                (scan_id,),
            ).fetchone()[0]
        )
        ident_count = int(conn.execute("SELECT count(*) FROM document_identifiers").fetchone()[0])
        ident_fts = int(conn.execute("SELECT count(*) FROM identifier_fts").fetchone()[0])
        results.append(
            _check(
                "identifier_fts_parity",
                ident_count == ident_fts,
                f"identifiers={ident_count}, fts={ident_fts}",
            )
        )
        invalid_offsets = int(
            conn.execute(
                "SELECT count(*) FROM document_identifiers i "
                "JOIN page_text p ON p.doc_id = i.doc_id "
                "AND p.page_number = i.page_number "
                "WHERE instr(p.text_content, char(0)) = 0 "
                "AND (i.start_offset < 0 OR i.end_offset <= i.start_offset "
                "OR i.end_offset > length(p.text_content))"
            ).fetchone()[0]
        )
        results.append(
            _check(
                "identifier_offsets",
                invalid_offsets == 0,
                f"invalid_offsets={invalid_offsets}",
            )
        )
        mismatch = int(
            conn.execute(
                "SELECT count(*) FROM document_identifiers i "
                "JOIN page_text p ON p.doc_id = i.doc_id "
                "AND p.page_number = i.page_number "
                "WHERE instr(p.text_content, char(0)) = 0 "
                "AND substr(p.text_content, i.start_offset + 1, "
                "i.end_offset - i.start_offset) <> i.original"
            ).fetchone()[0]
        )
        results.append(
            _check(
                "identifier_original",
                mismatch == 0,
                f"mismatched_originals={mismatch}",
            )
        )

        results.append(
            _check(
                "error_rows",
                error_rows >= errors_i,
                f"rows={error_rows}, metric_errors={errors_i}",
            )
        )
        results.append(
            _check(
                "state_errors",
                int(state_errors) == errors_i,
                f"state={state_errors}, metrics={errors_i}",
            )
        )
        return results
    finally:
        conn.close()


def main() -> None:
    """CLI-точка входа."""
    parser = argparse.ArgumentParser(description="Проверка инвариантов сканирования")
    parser.add_argument("--db", required=True)
    parser.add_argument("--scan-id", type=int, default=None)
    args = parser.parse_args()

    results = verify_database(args.db, args.scan_id)
    payload = {
        "ok": all(item.ok for item in results),
        "checks": [asdict(item) for item in results],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    raise SystemExit(0 if payload["ok"] else 1)


if __name__ == "__main__":
    main()
