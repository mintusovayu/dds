# Масштабная проверка DDS перед продакшеном

Дата: 2026-11-19
Проверка выполнена на рабочей копии и локальной БД без destructive-операций
над боевой БД.

## 1. Статика и типы

```text
ruff check .                         All checks passed
mypy dds_core dds_web tools run.py   Success: no issues found in 116 source files
lint-imports                         Contracts: 5 kept, 0 broken
pip check                            No broken requirements found
node --check (app/search/filter)     OK
```

## 2. Тесты

```text
unit/API .......... 604 passed
smoke ............. 19 passed
coverage .......... 68%
```

Добавлены проверки:

- security: redirect/open-redirect, secure cookie, path traversal;
- фильтры ролей FD/AS/TQR;
- FTS-фильтрация по ролям;
- флаги T/A/F для relation-связей;
- FD/AS имена с `_FD`, `-FD`, без official revision.

## 3. API

Проверены все GET-маршруты через `/openapi.json`:

- documents, card, page text, download, render;
- highlights, batch;
- search, filters, themes;
- scan status/errors/metrics/progress;
- index status, modules, settings, diagnostics.

Результат: **200** для валидных запросов, **404** для отсутствующих
сущностей, **422** для невалидных query-параметров, **401** для
admin-only без сессии. Ошибок **500 не обнаружено**.

Проверены:

- пустой и мусорный поисковый запрос;
- `limit=0/501`, отрицательный offset;
- несуществующие документы;
- неверный пароль;
- path traversal в download;
- конкурентная нагрузка: **60 запросов, 12 потоков — 60×200, 0 ошибок**.

## 4. БД

```text
PRAGMA integrity_check     ok
PRAGMA foreign_key_check   без нарушений
schema_version             13
documents                  41 395
page_text                  128 402
text_index_fts             128 402
```

`tools/scan_invariants.py`:

```text
FTS/page_text parity       OK
identifier_fts parity      OK
foreign keys/integrity     OK
```

Миграция v11 → v13 на копии БД:

```text
status before: migratable
version after: 13
tables: document_families, document_relations,
        tqr_registry_entries, tqr_resolutions
integrity_check: ok
```

## 5. UI E2E

Проверено в Chromium:

- логин;
- поиск и таблица результатов;
- заголовки `Документ | T | A | F | Страницы | Фрагмент`;
- фильтры «Только FD/AS/TQR»;
- флаг T для TQR-affected документов;
- флаг F для FD;
- раскрытие страниц;
- настройки и поле TQR registry;
- responsive 1024/768 без горизонтального overflow;
- JS page errors: 0.

Локальные данные после rebuild:

```text
official = 37 444
tqr      = 2 656
fd       = 67
as       = 0
```

`A` пуст, потому что AS-документов в локальной БД нет.

## 6. Производительность

Медиана/максимум на локальной БД:

```text
search (20 results)   21.8 / 522.3 ms (первый запрос — прогрев)
document card          1.2 /   2.0 ms
page text              1.7 /   2.3 ms
index status           2.0 /   4.9 ms
```

Конкурентная нагрузка: 60 запросов / 12 потоков — 0.71 с, 100% 200.

## 7. Остаточные риски

1. Полная гарантия «нет никаких ошибок» невозможна; проверки
   покрывают статику, контракты, БД, UI и типовые отказы.
2. AS-флаги не проверены на реальных AS-документах локальной БД,
   потому что их там нет; unit-тест с AS fixture проходит.
3. Legacy SQL в module/reference/scan_pipeline остаётся
   в allowlist architecture-rules.
4. Полный production-скан 150k PDF не запускался (тяжёлая
   операция на NTFS); проверялись текущая БД и локальные тесты.
