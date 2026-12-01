# Ускорение целевой БД DDS

Дата: 2026-11-23 (Asia/Anadyr)

## 1. Исходные данные

Скопированная с целевой станции БД:

```text
/run/media/amin/Shared/dds_base_target/dds_database.db
28 GB
page_size       4096
page_count      7 310 461
freelist_count  727
journal_mode    WAL
```

Содержимое:

```text
documents              154 060
document_families       59 277
document_family_members 153 081
page_text            2 293 577
```

Логи:

```text
dds_logs_target/dds.log
dds_logs_target/dds-supervisor-worker.log
```

В логах нет `database is locked`; проблема не в блокировке записи,
а в полном чтении файла и в неудачном плане запроса.

## 2. Найденные причины

### P1. Чтение всего 28-GB файла ради 16 байт

`inspect_database()` делал:

```python
info["header"] = p.read_bytes()[:16]
```

`Path.read_bytes()` читает весь файл. На копии 28 ГБ вызов
`/api/database/health` зависал более 120 секунд и мог забирать
память. Это же затрагивало `/api/readyz` и `/api/system/metrics`.

Исправлено:

```python
with p.open("rb") as header_file:
    info["header"] = header_file.read(16)
```

Проверка на копии:

```text
inspect_database(fast)   0.039 s
```

### P2. Полный скан `document_family_members`

Логи содержали два `db.query_slow`:

```text
1076 ms
2397 ms
```

Запрос:

```sql
SELECT ...
FROM document_families f
JOIN document_family_members m ON m.family_id = f.family_id
JOIN documents d ON d.doc_id = m.doc_id
WHERE f.family_key LIKE '...-%'
  AND m.role = 'official'
ORDER BY f.family_key
```

План:

```text
SCAN m
SEARCH f USING INDEX sqlite_autoindex_document_families_1 (family_id=?)
SEARCH d USING INDEX sqlite_autoindex_documents_1 (doc_id=?)
USE TEMP B-TREE FOR ORDER BY
```

`LIKE` по умолчанию регистронезависимый, поэтому SQLite не мог
использовать уникальный BINARY-индекс `document_families(family_key)`.
Он сканировал все 153 081 member-строк.

Исправлено: префикс заменён на диапазон:

```sql
WHERE f.family_key >= ? AND f.family_key < ?
  AND m.role = 'official'
```

с границами:

```text
prefix + "-"
prefix + "."
```

Проверка на копии для `1800-0000-042`:

```text
LIKE,  полный SELECT   0.101 s
range, полный SELECT   0.0023 s
range, COUNT            0.0025 s
```

Ускорение примерно в 40–100 раз; план стал:

```text
SEARCH f USING UNIQUE INDEX ... (family_key>? AND family_key<?)
SEARCH m USING INDEX idx_family_members_family (family_id=? AND role=?)
SEARCH d USING UNIQUE INDEX ... (doc_id=?)
```

Тот же диапазон применён к:

- `set_members`;
- `set_all_members`;
- `set_gen_identifiers`.

Это устраняет медленную загрузку карточки документа и комплекта.

### P3. Тяжёлый `/api/index/status` на загрузке

Фронтенд автоматически вызывал `/api/index/status?refresh=true`.
В логах:

```text
18 запросов, p50 3116 ms, max 10 282 ms
```

Полный обход каталога РД (154 060 файлов) не должен запускаться
при открытии страницы. Исправлено ранее:

- авто-refresh убран;
- состояние `unknown` показывается нейтрально;
- пересчёт — по клику.

### P4. Быстрый health больше не считает большие таблицы

Ранее `deep=false` считал:

```text
page_text, text_index_fts, document_native_files
```

Теперь эти `COUNT(*)` выполняются только в `deep=true`.
Активная и исходная БД дедуплицируются.

### P5. Лишний DISTINCT в пустом поиске

Пустой поиск без модульных joins использовал:

```sql
SELECT DISTINCT d.doc_id, d.file_path, d.last_modified
FROM documents d
ORDER BY d.file_path COLLATE NOCASE
LIMIT 16
```

`DISTINCT` создавал TEMP B-TREE по всем 154 060 документам.

Теперь `DISTINCT` добавляется только при наличии join с модульными
VIEW; для обычной фильтрации по `documents` он не нужен.

На копии БД:

```text
empty search до   991.5 ms
empty search после 22.4 ms
```

То же для `COUNT(DISTINCT)` без module joins.

## 3. Итог по измерениям

```text
inspect_database(fast)             0.004–0.039 s  (было >120 s)
family query, full SELECT LIKE     0.101 s
family query, full SELECT range    0.0023 s
empty search                      22.4 ms  (было 991.5 ms)
16 concurrent readers, 320 queries

p50  0.1 ms
p95  0.38 ms
max  0.88 ms
errors 0
```

Дополнительно:

```text
unit/API .......................... 1026 passed, 2 warnings
smoke/Playwright .................. 48 passed
ruff .............................. passed
mypy .............................. 202 files, strict
```

## 4. Что делать на целевой станции

Схему БД менять не нужно. Нужно доставить обновлённые:

```text
dds_core/infrastructure/database_diagnostics.py
dds_core/infrastructure/sqlite_document_card_repository.py
dds_core/application/database_maintenance_service.py
dds_web/routers/scan.py
dds_web/static/js/scan_monitor.js
dds_web/static/js/settings_api.js
dds_web/static/js/settings.js
```

и перезапустить application worker.

После restart:

```text
GET /api/database/health (admin)     должен отвечать < 1 s
GET /api/documents/{id}/card          не должен ждать 1–2.5 s
GET /api/readyz                       не должен читать 28 GB
GET /api/index/status                 без автоматического refresh
```

Deep-проверку (`integrity_check`/`foreign_key_check`) на 28 ГБ
запускать только отдельно и осознанно; она не входит в обычный health.


## 5. Профиль поиска

На копии БД, read-only:

```text
FTS «гидро»       p50  43.5 ms, max  516 ms
FTS «корпус»      p50 411.2 ms, max 6059 ms
empty search      p50  ~22 ms
```

Для широких терминов (`корпус`, 49 421 совпавшая страница) основная
цена — FTS-сканирование и формирование сниппетов, а не карточка
set/health. Это ограничение полнотекстового поиска, не блокировка БД.

Кэш результатов поиска уже есть (128 записей, TTL 15 с); для
горячих запросов можно увеличить TTL, но обязательно инвалидировать
его после сканирования.

## 6. Что ещё стоит рассмотреть

Приоритет 1 — безопасно:

- кэш карточек/комплектов на 30–60 с с инвалидацией после scan;
- кэш результатов поиска для горячих запросов (текущий TTL 15 с);
- отдельный `ANALYZE` после крупного scan, не при старте.

Приоритет 2 — только после замера:

- увеличить `DB_CACHE_SIZE_PAGES` (сейчас фактически 4 МБ на
  соединение; комментарий в config обещает 64 МБ);
- проверить `mmap_size` и число read-соединений под RAM/диск;
- индекс `documents(file_path COLLATE NOCASE)` для пустого списка
  и имя-сортировки (потребует миграцию схемы);
- разнести FTS/большие page_text на отдельный диск.

Приоритет 3 — не делать без отдельного окна:

- `VACUUM` 28 ГБ;
- полный `integrity_check`;
- массовые covering-индексы;
- `temp_store=MEMORY` на большой БД.
