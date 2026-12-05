# Очистка БД и устаревших файлов

Дата: 2026-12-02

## 1. Активная БД

Выбрана последняя полная копия `stage4_db_copy.db` (schema28,
154 060 документов). Перед удалением проверено:

```text
PRAGMA quick_check → ok
schema 28
documents 154 060
page_text 2 293 577
```

Создана активная БД через SQLite `.backup`:

```text
dds_base/dds_database.db
```

После миграции:

```text
schema 29
PRAGMA quick_check → ok
documents 154 060
page_text 2 293 577
```

`config.json`:

```json
"dds": {"db_path": "dds_base/dds_database.db"}
```

Сохранены активные sidecar-хранилища:

- `dds_base/dds_database.db.auth.sqlite`;
- `dds_base/dds_database.db.scan_events.sqlite`.

## 2. Удалено

Удалены копии и sidecars:

- `stage2_db.db*` (schema20);
- `stage2_db_v19.db*`;
- `stage4_db_copy.db*`;
- `stage2_db.db.sha256`, `stage2_db_v19.db.sha256`,
  `stage4_db_copy.db.sha256`;
- instance/leader locks старых копий.

Удалены runtime/временные:

- `dds_logs.zip`;
- `dds-startup-status.json`;
- `stage4-copy-config.json`;
- `target-copy-config.json`.

Удалены generated caches:

- `.mypy_cache`, `.pytest_cache`, `.ruff_cache`;
- `__pycache__`;
- `.coverage*`.

Удалены старые release-артефакты; оставлены:

```text
dist/dds-1.1.88.zip   (rollback)
dist/dds-1.1.89.zip   (active)
```

## 3. Проверка после очистки

```text
find . -type f \( -name '*.db' -o -name '*.sqlite' \)
→ только dds_base/dds_database.db + auth/scan_events

PRAGMA quick_check → ok
schema 29
documents 154 060
page_text 2 293 577
```

Свободное место: ~65 ГБ.

## 4. Ограничение

`dds_base/dds_database.db` — локальная активная версия.
Target `192.168.0.151` недоступен; target DB не затрагивалась.
