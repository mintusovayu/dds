"""Stage 2: построить external-content FTS5 без дублирования текста.

.. deprecated:: 1.1.98
   Legacy external-content FTS migration. Use schema31 migration
   (``tools/migrate_v31.py``) for current databases.

Операция выполняется на writable-копии БД в окне обслуживания.
Исходная БД не должна быть production-файлом: инструмент меняет схему.

Результат:

  page_text:
    doc_id, page_number, text_content, normalized_text
  text_index_fts:
    FTS-индекс только по normalized_text
    content='page_text', content_rowid='rowid'
"""

from __future__ import annotations

import argparse
import sqlite3
import time
from pathlib import Path

from dds_core.domain.text_normalization import normalize_text

PAGE_TEXT_NORMALIZED = "normalized_text"

_EXTERNAL_FTS = """
CREATE VIRTUAL TABLE text_index_fts USING fts5(
    doc_id UNINDEXED,
    page_number UNINDEXED,
    text_content UNINDEXED,
    normalized_text,
    content='page_text',
    content_rowid='rowid',
    tokenize='unicode61'
)
"""

_TRIGGERS = (
    """
    CREATE TRIGGER page_text_ai AFTER INSERT ON page_text BEGIN
      INSERT INTO text_index_fts(rowid, doc_id, page_number, text_content, normalized_text)
      VALUES (new.rowid, new.doc_id, new.page_number, new.text_content, new.normalized_text);
    END
    """,
    """
    CREATE TRIGGER page_text_ad AFTER DELETE ON page_text BEGIN
      INSERT INTO text_index_fts(
        text_index_fts, rowid, doc_id, page_number, text_content, normalized_text
      ) VALUES ('delete', old.rowid, old.doc_id, old.page_number,
                old.text_content, old.normalized_text);
    END
    """,
    """
    CREATE TRIGGER page_text_au AFTER UPDATE ON page_text BEGIN
      INSERT INTO text_index_fts(
        text_index_fts, rowid, doc_id, page_number, text_content, normalized_text
      ) VALUES ('delete', old.rowid, old.doc_id, old.page_number,
                old.text_content, old.normalized_text);
      INSERT INTO text_index_fts(rowid, doc_id, page_number, text_content, normalized_text)
      VALUES (new.rowid, new.doc_id, new.page_number, new.text_content, new.normalized_text);
    END
    """,
)


def migrate(db_path: str, batch_size: int = 5000) -> dict[str, int | float]:
    """Выполняет миграцию батчами, не удерживая гигантский WAL.

    Схема и данные остаются в staging-копии. Исходную БД нужно
    использовать только после успешного benchmark и Stage 3 cutover.
    """
    p = Path(db_path)
    if not p.is_file():
        raise FileNotFoundError(db_path)
    started = time.perf_counter()
    conn = sqlite3.connect(str(p), timeout=120)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA wal_autocheckpoint=1000")
    try:
        columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(page_text)")}
        if PAGE_TEXT_NORMALIZED not in columns:
            conn.execute(
                "ALTER TABLE page_text ADD COLUMN normalized_text TEXT NOT NULL DEFAULT ''"
            )
            conn.commit()

        # Normalized text уже есть в старом FTS. Переносим только его
        # во временную таблицу (TEMP DB, не основной WAL), затем
        # обновляем page_text батчами.
        conn.execute("DROP TABLE IF EXISTS temp._stage2_norm")
        conn.execute(
            "CREATE TEMP TABLE _stage2_norm ("
            "doc_id TEXT NOT NULL, page_number INTEGER NOT NULL, "
            "normalized_text TEXT NOT NULL, "
            "PRIMARY KEY (doc_id, page_number))"
        )
        conn.execute(
            "INSERT OR IGNORE INTO temp._stage2_norm(doc_id,page_number,normalized_text) "
            "SELECT doc_id,page_number,normalized_text FROM text_index_fts"
        )
        conn.commit()
        max_rowid = int(conn.execute("SELECT COALESCE(MAX(rowid),0) FROM page_text").fetchone()[0])
        for start_rowid in range(0, max_rowid + 1, batch_size):
            conn.execute(
                "UPDATE page_text SET normalized_text = COALESCE(("
                "SELECT n.normalized_text FROM temp._stage2_norm n "
                "WHERE n.doc_id=page_text.doc_id AND n.page_number=page_text.page_number"
                "), '') WHERE rowid >= ? AND rowid < ?",
                (start_rowid, start_rowid + batch_size),
            )
            conn.commit()
        # Fallback для страниц, отсутствовавших в старом FTS.
        missing_rows = conn.execute(
            "SELECT rowid,text_content FROM page_text WHERE normalized_text='' LIMIT ?",
            (batch_size,),
        ).fetchall()
        while missing_rows:
            for rowid, text in missing_rows:
                conn.execute(
                    "UPDATE page_text SET normalized_text=? WHERE rowid=?",
                    (normalize_text(str(text)), rowid),
                )
            conn.commit()
            missing_rows = conn.execute(
                "SELECT rowid,text_content FROM page_text WHERE normalized_text='' LIMIT ?",
                (batch_size,),
            ).fetchall()
        missing = int(
            conn.execute("SELECT COUNT(*) FROM page_text WHERE normalized_text=''").fetchone()[0]
        )
        conn.execute("DROP TABLE temp._stage2_norm")
        conn.commit()

        # Old FTS and page_map are obsolete after normalized is in page_text.
        conn.execute("DROP TABLE IF EXISTS text_index_fts")
        conn.execute("DROP TABLE IF EXISTS text_index_page_map")
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

        # Delete journal avoids huge WAL for the external-content rebuild.
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute(_EXTERNAL_FTS)
        for sql in _TRIGGERS:
            conn.execute(sql)
        conn.execute("INSERT INTO text_index_fts(text_index_fts) VALUES('rebuild')")
        conn.execute("DELETE FROM schema_version")
        conn.execute(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (18, datetime('now'), 'Stage 2 external-content FTS5')"
        )
        conn.commit()
        pages = int(conn.execute("SELECT COUNT(*) FROM page_text").fetchone()[0])
        fts = int(conn.execute("SELECT COUNT(*) FROM text_index_fts").fetchone()[0])
        size = p.stat().st_size
        return {
            "pages": pages,
            "fts_rows": fts,
            "missing_normalized": missing,
            "size_bytes": int(size),
            "seconds": round(time.perf_counter() - started, 3),
        }
    except BaseException:
        try:
            conn.rollback()
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Подтвердить изменение writable-копии (обязательно).",
    )
    args = parser.parse_args()
    if not args.confirm:
        raise SystemExit("Отказ: укажите --confirm для изменения writable-копии.")
    print(migrate(args.db))


if __name__ == "__main__":
    main()
