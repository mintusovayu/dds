# Recovery-режим и безопасная диагностика БД

## Принцип

Ошибка БД не должна мешать запуску веб-интерфейса. Исходная БД
**никогда не перезаписывается и не удаляется автоматически**.

При старте:

1. `run.py` выполняет preflight:
   - открытие;
   - `schema_status`;
   - `PRAGMA quick_check`;
   - миграцию при необходимости.
2. При любой ошибке:
   - исходная БД сохраняется;
   - создаётся отдельная recovery-БД;
   - DDS запускается на ней.
3. Если preflight прошёл, но `create_components` всё равно упал
   на БД, lifespan повторяет запуск на recovery-БД.
4. Recovery-БД создаётся рядом с исходной (если каталог writable)
   или в системном temp-каталоге.
5. Если в `backups/` есть валидный backup, recovery-БД создаётся
   **из последнего валидного backup**; если валидного backup нет,
   DDS всё равно запускается с пустой recovery-БД. Backup не является
   условием старта (см. `DDS_RECOVERY_EMPTY=1`).

## Восстановление

```text
GET  /api/database/restore/candidates
POST /api/database/restore
```

Восстановление:

- доступно администратору только в recovery-режиме;
- принимает только путь из списка валидных кандидатов;
- копирует backup через SQLite backup API;
- проверяет `quick_check` копии;
- сохраняет повреждённый original как `*.corrupt.<timestamp>.db`;
- атомарно заменяет original;
- требует перезапуска DDS.

В recovery-banner есть кнопка «Восстановить из backup» с выбором
кандидата и подтверждением.

## Диагностика

```text
GET /api/database/health
```

Только администратор. Возвращает:

- режим `normal`/`recovery`;
- причину recovery;
- активную БД: путь, размер, `quick_check`, schema version,
  количество documents/page_text/FTS/native;
- исходную БД: те же безопасные read-only проверки;
- рекомендации без автоматического `VACUUM`/`REINDEX`.

Проверки выполняются через `mode=ro`; исходная БД не изменяется.

## UI

В recovery-режиме в интерфейсе показывается предупреждение:

```text
DDS работает на аварийной recovery-БД.
Исходная база данных не изменяется.
```

со ссылкой на `/api/database/health`.

## Ограничения

- Recovery-БД пустая: поиск не содержит старых документов.
- Это безопасный режим запуска и диагностики, а не автоматическое
  восстановление повреждённого файла.
- Для восстановления используйте backup или SQLite `.recover`
  после копирования исходного файла.

Нормативная политика: [backup-restore-policy.md](backup-restore-policy.md).

## Сжатые backup

Backup создаётся в сжатом формате:

```text
dds_backup_<timestamp>.db.zst
dds_backup_<timestamp>.db.zst.json
```

Основной кодек — xz preset 6 (потоково); gzip используется только
для legacy-вызовов. Перед сохранением backup проверяется
`quick_check`, после сжатия проверяется распакованная копия,
metadata пишется атомарно с fsync.

Текущий reserve-backup:

```text
dds_before_native_unique_20261120_0208.db.zst   385 MiB
```

Исходный SQLite был 2.8 GiB; сжатие ≈10.5 %.

## Подробный анализ original

```text
GET /api/database/health?deep=true
```

Проверяет:

- сигнатуру SQLite;
- права/размер/WAL/SHM;
- `quick_check`;
- схему и обязательные таблицы;
- `integrity_check`;
- `foreign_key_check`;
- дубликаты file_path;
- паритет page_text/FTS;
- свободные страницы;
- список проблем с рекомендуемым действием.

Исходная БД читается только в режиме `mode=ro` и не меняется.
