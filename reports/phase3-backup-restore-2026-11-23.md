# Этап 3. Backup и restore hardening

Дата: 2026-11-23

## 1. Цель

- консистентный backup работающей БД;
- проверка свободного места;
- checksum и metadata;
- retention;
- проверка backup перед restore;
- полная остановка worker перед заменой;
- очистка state sidecars;
- post-restore проверки;
- реальный rehearsal.

## 2. Backup

Реализовано в `database_backup.py`:

- SQLite backup API;
- xz;
- проверка `quick_check` распакованной копии;
- SHA-256 сжатого файла;
- metadata:
  ```text
  source_size_bytes
  size_bytes
  compression_ratio
  sha256
  quick_check
  schema_version
  documents
  ```
- проверка свободного места:
  ```text
  plain snapshot + check copy + compressed
  required ≈ source * 2 + 128 МБ
  ```
- уникальный timestamp при двух backup в одну секунду;
- retention:
  ```text
  dds.backup_keep = 30
  ```
  (0 отключает удаление).

Функции:

```text
sha256_file
verify_backup_file
prune_backups
create_compressed_backup
```

## 3. Restore

`restore_from_backup` теперь:

1. проверяет SHA-256, если metadata содержит checksum;
2. поддерживает старые backup без sha256;
3. materialize во временный stage;
4. quick_check;
5. проверка schema version;
6. `foreign_key_check`;
7. сохраняет старую БД как `.corrupt.*`;
8. атомарно заменяет основную БД;
9. удаляет state sidecars:
   ```text
   -wal
   -shm
   .scan_events.sqlite*
   .scan_commands.sqlite*
   ```
10. сохраняет auth store:
    ```text
    .auth.sqlite*
    ```
11. возвращает:
    ```text
    preserved_original
    foreign_key_violations
    removed_sidecars
    ```

Supervisor перед restore останавливает application worker, теперь
через process tree; scan-worker останавливается в shutdown до
закрытия БД.

## 4. Реальный backup

Штатный supervisor backup:

```text
POST /api/bootstrap/backup
```

Результат:

```text
backup       dds_base/backups/dds_backup_20261123_124605.db.xz
source       3 005 112 320 байт
compressed     332 239 756 байт
ratio          9,045 : 1
compression    88,94 %
sha256         1d88d11d40a47cb449000402ed88fe57a4fa39516a048e7187e599995ba79050
quick_check    ok
schema         16
documents      41 395
duration       ~10 мин 8 с
```

Metadata записана в `.db.xz.json`.

## 5. Реальный restore

Использован тот же backup через:

```text
POST /api/bootstrap/restore
```

Результат:

```json
{
  "restored": true,
  "schema_version": 16,
  "documents": 41395,
  "foreign_key_violations": 0,
  "preserved_original": "...db.corrupt.20261123_130002.db",
  "removed_sidecars": [
    "...db.scan_events.sqlite",
    "...db.scan_commands.sqlite"
  ]
}
```

Проверено после restore:

```text
/healthz           200 ready
login              OK
search "гидро"     30 документов
documents          41 395
FTS                128 402
TQR entries        219
```

Auth store сохранён: вход admin работает.
Старая БД сохранена как `*.corrupt.*` (2,8 ГБ).

## 6. Тесты

Добавлены:

```text
test_backup_metadata_checksum_and_ratio
test_backup_checksum_detects_tamper
test_backup_refuses_insufficient_space
test_prune_backups_keeps_latest
test_restore_removes_state_sidecars_but_preserves_auth
test_restore_rejects_tampered_checksum
test_backup_keep_validation
```

Результат:

```text
unit/API .................................. 982 passed, 2 warnings
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 194 files, strict
```

## 7. Ограничения

- Offsite-копирование не автоматизировано: backup остаётся
  локальным; нужна внешняя политика/задание.
- Старые backup без sha256 совместимы, но не защищены от
  незаметного повреждения.
- `.corrupt.*` сохраняется бессрочно; нужна политика очистки.
- Windows file locks для restore требуют Windows-smoke.

## 8. Готовность к этапу 4

Этап 3 закрыт:

- backup metadata/checksum работает;
- retention настраивается;
- free-space preflight есть;
- restore проверяет backup;
- sidecars очищаются;
- auth сохраняется;
- FK/quick_check проверяются;
- реальный backup и restore выполнены;
- поиск/TQR/индексы после restore работают.

**К этапу 4 — update/rollback — готов.**
