# Phase P3: performance

Дата: 2026-12-02  
Версия: **1.1.96**  
Tag: `v1.1.96-p3`  
Схема: **31**

## R-030. Tag page-size

Уже согласовано в P1: UI/API/repository принимают 1..500.
Тест на 120 тегов с `limit=500` проходит.

## R-031. Trigram-индекс тегов

Добавлена схема v31:

```text
tag_search_fts FTS5(
  tag,
  content='tag_entity',
  content_rowid='rowid',
  tokenize='trigram'
)
```

Триггеры `INSERT/DELETE/UPDATE` поддерживают внешний контент.
Запросы длиной ≥3 идут через FTS; короткие — через прежний
`LIKE` fallback. Точный `type_code` сохраняется в выдаче.

Миграция v30→31 на копии target-БД:

```text
schema 30 -> 31: 1.07 s
tag_search_fts:  135 996 rows
```

Замеры на копии (limit=50):

```text
tag '1550'   p50 23.1 ms, p95 23.8 ms, total 392
tag '0008'   p50 23.4 ms, p95 23.7 ms, total 791
```

До изменения target давал p50 ~125 ms. Короткие запросы (`CC`,
`A`, 2 символа) остаются на `LIKE` fallback.

## R-032. Doc FTS temp B-tree

Query plan по-прежнему содержит `USE TEMP B-TREE FOR ORDER BY`:
BM25-сортировка top-N не может быть полностью убрана без
материализации query-specific рангов.

Решение: **принять с бюджетом**, не менять семантику выдачи.

Измерения на копии (warm):

```text
search 'гидро'   p50 72.3 ms, p95 74.0 ms
search 'корпус'  p50 70.8 ms, p95 71.9 ms
```

Первый холодный запрос был 423/2505 ms из-за прогрева page cache;
SLO проверяется после прогрева. Raw FTS-запрос — 0.1 ms; основная
цена — count/group/sort.

## R-033. Response guards

- `page_limit` больше не возвращает неограниченное число страниц:
  `0` → 100, максимум 100 page hits на документ;
- `limit` остаётся ≤500;
- полный текст страниц — отдельный endpoint.

## R-034. Tag rebuild memory

- `execute_write_many()` принимает ленивый iterable и не строит
  полный список statement-ов;
- evidence/relations в `rebuild()` пишутся в `_SpoolList`
  (TemporaryFile + pickle), а не держатся в RAM;
- запись остаётся одной транзакцией, поэтому rebuild атомарен;
- entities/aliases остаются в памяти.

## R-035. Load probe

Добавлен `tools/load_probe.py`:

```bash
python tools/load_probe.py --db ... \
  --query гидро --query корпус \
  --tag 1550 --tag 0008 --iterations 20
```

Он проверяет schema/parity and p50/p95 для search/tag без HTTP.
Результаты локальной копии приведены выше; target отключён.

## R-036. Target baseline

Target отключён пользователем, новый baseline не снимался. В
качестве предыдущего baseline используются замеры аудита:

```text
search p50 23.8–25.3 ms, p95 31.6–32.6 ms
tags 1550 p50 125.2 ms
40 concurrent p50 87.8 ms, max 119.7 ms
```

## Проверки

```text
unit .......................... 1227 passed
smoke ......................... 94 passed
ruff .......................... clean
mypy .......................... 257 files, no issues
docs consistency .............. OK
migration copy v30->v31 ....... OK, 1.07 s
```

## Release

Собран из clean tag `v1.1.96-p3`:

```text
dist/dds-1.1.96.zip
files: 245
size:  1 003 504 bytes
SHA-256:
1a89936127b883788a96ca0fa4c7d770446eb690bc7897a485c2cbc683592dfa
verify: OK
```

## Target

```text
target:     1.1.92 / schema 30
state:      offline
P3 deploy:  not performed
```

Перед первым запуском 1.1.96 на target нужен offline
`tools/migrate_v31.py --apply` с backup; затем canary.

## Готовность к P4

P3 performance завершён: trigram tag search, response guard,
streaming rebuild, load probe и schema31 migration готовы.
Можно переходить к P4: reverse proxy/TLS, supervisor exposure,
deployment gate.
