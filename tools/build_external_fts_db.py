"""Stage 2: построить новую БД с external-content FTS5.

.. deprecated:: 1.1.98
   Legacy external-content FTS (schema <=17) path. Current DDS uses
   contentless page FTS + document_search_fts (schema 30/31).

Источник открывается только для чтения. Результат — отдельная
writable-копия, которую можно прогнать через baseline, golden parity
и только затем использовать в Stage 3 cutover.
"""

from __future__ import annotations

import argparse
import sqlite3
import time
from pathlib import Path

from dds_core.domain.text_normalization import normalize_text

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


def build(source: str, output: str, batch_size: int = 5000) -> dict[str, int | float]:
    src = Path(source)
    out = Path(output)
    if not src.is_file():
        raise FileNotFoundError(source)
    if out.exists():
        raise FileExistsError(f"output exists: {output}")
    started = time.perf_counter()
    out_conn = sqlite3.connect(str(out), timeout=120)
    out_conn.execute("PRAGMA journal_mode=WAL")
    out_conn.execute("PRAGMA synchronous=NORMAL")
    out_conn.execute("PRAGMA foreign_keys=OFF")
    out_conn.execute(f"ATTACH DATABASE '{src}' AS src")
    source_attached = True
    try:
        # Create a normal schema first; its old FTS/page_map are replaced.
        from dds_core.infrastructure.database import DatabaseManager
        from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter

        adapter = SQLiteAdapter(str(out))
        try:
            DatabaseManager(adapter).ensure_all()
        finally:
            adapter.close()
        out_conn.execute("DROP TABLE IF EXISTS main.text_index_fts")
        out_conn.execute("DROP TABLE IF EXISTS main.text_index_page_map")
        out_conn.execute("DROP TABLE IF EXISTS main.page_text")
        out_conn.execute(
            "CREATE TABLE main.page_text ("
            "doc_id TEXT NOT NULL, page_number INTEGER NOT NULL, "
            "text_content TEXT NOT NULL, normalized_text TEXT NOT NULL DEFAULT '', "
            "PRIMARY KEY (doc_id, page_number), "
            "FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE)"
        )
        out_conn.execute(
            "CREATE TEMP TABLE _stage2_norm ("
            "doc_id TEXT NOT NULL, page_number INTEGER NOT NULL, "
            "normalized_text TEXT NOT NULL, PRIMARY KEY (doc_id, page_number))"
        )
        # Stream the old FTS normalized text into a temporary mapping.
        cur = out_conn.execute(
            "SELECT doc_id, page_number, normalized_text FROM src.text_index_fts"
        )
        batch: list[tuple] = []
        while True:
            rows = cur.fetchmany(batch_size)
            if not rows:
                break
            batch.extend(rows)
            if len(batch) >= batch_size:
                out_conn.executemany(
                    "INSERT OR IGNORE INTO temp._stage2_norm VALUES (?,?,?)", batch
                )
                out_conn.commit()
                batch = []
        if batch:
            out_conn.executemany("INSERT OR IGNORE INTO temp._stage2_norm VALUES (?,?,?)", batch)
            out_conn.commit()

        # Copy page text and normalized once.
        out_conn.execute(
            "INSERT INTO page_text(doc_id,page_number,text_content,normalized_text) "
            "SELECT p.doc_id,p.page_number,p.text_content,"
            "       COALESCE(n.normalized_text,'') "
            "FROM src.page_text p LEFT JOIN temp._stage2_norm n "
            "ON n.doc_id=p.doc_id AND n.page_number=p.page_number"
        )
        out_conn.commit()
        missing = out_conn.execute(
            "SELECT COUNT(*) FROM page_text WHERE normalized_text=''"
        ).fetchone()[0]
        # Rare fallback: old FTS could miss a page.
        if missing:
            rows = out_conn.execute(
                "SELECT rowid,text_content FROM page_text WHERE normalized_text=''"
            ).fetchall()
            for rowid, text in rows:
                out_conn.execute(
                    "UPDATE page_text SET normalized_text=? WHERE rowid=?",
                    (normalize_text(str(text)), rowid),
                )
            out_conn.commit()

        # Copy ordinary (non-FTS/non-page-text) tables. FTS shadow tables
        # and the obsolete page map are intentionally skipped.
        names = [
            str(row[0])
            for row in out_conn.execute(
                "SELECT name FROM src.sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' "
                "AND name NOT IN ('page_text','text_index_fts','text_index_page_map',"
                "'schema_version','identifier_fts') "
                "AND name NOT LIKE 'text_index_fts_%'"
            )
        ]
        for name in names:
            target_exists = out_conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
            ).fetchone()
            if not target_exists:
                continue
            cols_src = [r[1] for r in out_conn.execute(f'PRAGMA src.table_info("{name}")')]
            cols_dst = [r[1] for r in out_conn.execute(f'PRAGMA main.table_info("{name}")')]
            cols = [c for c in cols_src if c in cols_dst]
            if not cols:
                continue
            quoted = ",".join(f'"{c}"' for c in cols)
            out_conn.execute(
                f'INSERT OR REPLACE INTO main."{name}" ({quoted}) SELECT {quoted} FROM src."{name}"'
            )
            out_conn.commit()

        out_conn.execute("DROP TABLE temp._stage2_norm")
        out_conn.commit()
        # Read-only source attachment makes journal/checkpoint operations
        # on the connection fail with "readonly database" in SQLite.
        out_conn.execute("DETACH DATABASE src")
        source_attached = False
        out_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        out_conn.execute("PRAGMA journal_mode=DELETE")
        out_conn.execute(_EXTERNAL_FTS)
        for sql in _TRIGGERS:
            out_conn.execute(sql)
        out_conn.execute("INSERT INTO text_index_fts(text_index_fts) VALUES('rebuild')")
        out_conn.execute("DELETE FROM schema_version")
        out_conn.execute(
            "INSERT INTO schema_version(version,applied_at,description) "
            "VALUES (18,datetime('now'),'Stage 2 external-content FTS5')"
        )
        out_conn.commit()
        pages = out_conn.execute("SELECT COUNT(*) FROM page_text").fetchone()[0]
        fts = out_conn.execute("SELECT COUNT(*) FROM text_index_fts").fetchone()[0]
        return {
            "pages": int(pages),
            "fts_rows": int(fts),
            "missing_normalized": int(missing),
            "size_bytes": out.stat().st_size,
            "seconds": round(time.perf_counter() - started, 3),
        }
    except BaseException:
        out_conn.rollback()
        raise
    finally:
        if source_attached:
            try:
                out_conn.execute("DETACH DATABASE src")
            except sqlite3.Error:
                pass
        out_conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    if not args.confirm:
        raise SystemExit("Отказ: укажите --confirm (создаётся writable-копия).")
    print(build(args.source, args.output))


if __name__ == "__main__":
    main()
