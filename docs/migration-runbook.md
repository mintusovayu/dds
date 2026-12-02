# DDS migration and rollback runbook

## Preconditions

- target maintenance window;
- write access to the database directory;
- free space: at least `2 × DB size + 128 MiB` for the compressed
  backup gate (see `create_compressed_backup`);
- current instance stopped or startup preflight is allowed to hold
  the instance lock.

## Automatic backup gate

`run.py` now creates a compressed `dds_backup_*.db.xz` plus metadata
before applying a migratable schema. If backup creation fails, the
migration is aborted and DDS starts in safe recovery mode. The
database is not modified.

The backup is written to:

```text
<db_path parent>/backups/
```

and is visible to the existing backup/restore API.

## Manual pre-migration checkpoint

For a release script or an exceptional repair, create a plain copy
after stopping DDS:

```powershell
Copy-Item C:\DDS\app\dds_base\dds_database.db `
  C:\DDS\app\dds_base\dds_database.db.pre-vNEXT -Force
```

Check the size and header; do not start a migration if the copy size
does not match the source.

The plain `.pre-vNEXT` file is a manual rollback artifact. It is not
the same as a compressed `dds_backup_*.db.xz` candidate and may not
appear in the normal restore list; use the manual procedure below.

## Migration

Preferred offline path:

```bash
python tools/migrate_v30.py --db /path/dds_database.db --apply --vacuum
```

Future schema tools must use the same backup gate. Do not run
`VACUUM` while DDS is serving requests.

## Verification

```sql
PRAGMA quick_check;
SELECT MAX(version) FROM schema_version;
SELECT COUNT(*) FROM documents;
SELECT COUNT(*) FROM page_text;
SELECT COUNT(*) FROM text_index_fts;
SELECT COUNT(*) FROM document_search_fts;
```

For schema 30, page/doc FTS counts must match:

```text
page_text == text_index_fts
documents == document_search_fts
```

## Rollback

1. Stop DDS.
2. Preserve the failed DB for diagnosis.
3. Restore the plain checkpoint over the active DB.
4. Remove `-wal`/`-shm` only after stopping DDS.
5. Restore the previous code directory.
6. Start DDS; verify `quick_check`, schema, counts and search.

```powershell
Stop-Service DDS -Force
Copy-Item C:\DDS\app\dds_base\dds_database.db.pre-vNEXT `
  C:\DDS\app\dds_base\dds_database.db -Force
Remove-Item C:\DDS\app\dds_base\dds_database.db-wal,
  C:\DDS\app\dds_base\dds_database.db-shm -ErrorAction SilentlyContinue
robocopy C:\DDS\app.pre-PREVIOUS C:\DDS\app dds_web dds_core run.py requirements.txt /E
Start-Service DDS
```

Do not remove the checkpoint until post-migration hypercare is
complete.

## Schema 31: tag trigram FTS

For a v30 database use the dedicated offline tool:

```bash
python tools/migrate_v31.py --db /path/dds_database.db --apply
```

It creates the compressed backup first, then builds
`tag_search_fts` and verifies `tag_entity`/`tag_search_fts` counts.
Post-check:

```sql
SELECT COUNT(*) FROM tag_entity;
SELECT COUNT(*) FROM tag_search_fts;
```

If the target SQLite build does not support the `trigram` tokenizer,
the migration fails before replacing data; use the v30 release until
the runtime is upgraded.
