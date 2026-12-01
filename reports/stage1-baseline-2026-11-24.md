# Stage 1: low-risk оптимизации и готовность к Stage 2

Дата: 2026-11-24
Статус: **completed — ready for Stage 2**

## 1. Что сделано

### 1.1 NOCASE-индекс для пустого списка

Миграция схемы:

```text
16 → 17
CREATE INDEX idx_documents_path_nocase
ON documents(file_path COLLATE NOCASE)
```

Проверка на writable-копии 28 ГБ:

```text
создание индекса       1.96 s
прирост размера БД     9.1 MB
empty query plan       SCAN documents USING INDEX idx_documents_path_nocase
empty query latency    5.11 ms warm (было 19.86 ms)
```

Частичный индекс `idx_family_official` был отдельно проверен:

- создание 0.65 s;
- query plan по-прежнему использует существующий
  `idx_family_members_family(family_id, role)`;
- **не добавлен**: избыточен и только увеличивает запись.

### 1.2 Кэш карточек документов

Добавлен кэш в `DocumentRelationService`:

```text
CARD_CACHE_SIZE         128
CARD_CACHE_TTL_SECONDS  30
```

Свойства:

- возвращается `deepcopy`, вызывающий код не может испортить кэш;
- invalidation при:
  - `rebuild`;
  - `refresh_incremental`;
  - `refresh_registry_links`;
  - `ensure_tqr_resolution(force=True)`;
  - завершении secondary scan.

### 1.3 Ленивые страницы поиска

API:

```text
GET /api/search?...&page_limit=N&doc_id=...
```

- `page_limit=0` — все страницы (совместимость);
- `page_limit=1` — первый сниппет + `pages_total`;
- `doc_id` — догрузка страниц одного документа.

UI:

- первый ответ поиска содержит `pages_total` и первую страницу;
- при раскрытии документа запрашиваются остальные страницы;
- строки страниц не строятся для свёрнутых результатов;
- `termsByPage` обновляется после ленивой загрузки.

Проверка:

```text
Smoke: первый ответ page_limit=1 → «3 шт.»
       раскрытие → запрос с doc_id → 3 строки страниц
Unit: page_limit не меняет total; doc_id фильтрует документ
```

### 1.4 Search cache

Ключ кэша расширен:

```text
query, limit, offset, filters..., doc_id, page_limit
```

Это исключает выдачу результата с другим page_limit из кэша.

## 2. Baseline Stage 1

Warm-прогон на `stage1_db_copy.db` (schema v17, NOCASE-индекс):

```text
queries                100
errors                   0
p50                 91.38 ms
p95               1 169.85 ms
max               3 030.59 ms
empty search          5.11 ms
family range         0.01 ms
16 concurrent        160 queries, errors 0
```

Сравнение с Stage 0 (тот же golden set):

```text
              Stage 0       Stage 1 warm
p50           108.61 ms      91.38 ms
p95         2 580.51 ms   1 169.85 ms
max         5 000.88 ms   3 030.59 ms
empty search  19.86 ms       5.11 ms
```

Разница p95/max частично объясняется прогревом локальной копии;
главный детерминированный результат — empty search и query plan.

## 3. Golden parity

Сравнение Stage 0 и Stage 1:

```text
queries        100
missing          0
extra            0
result diffs     0
zero results     9
errors           0
```

Top-10 doc_id/strанниц совпадают.

## 4. Query plans

```text
family LIKE:
  SCAN m + TEMP B-TREE

family range:
  SEARCH f USING UNIQUE INDEX
  SEARCH m USING idx_family_members_family
  SEARCH d USING UNIQUE INDEX

empty search Stage 0:
  SCAN documents + TEMP B-TREE

empty search Stage 1:
  SCAN documents USING INDEX idx_documents_path_nocase
```

## 5. Тесты

```text
unit/API .................................. 1033 passed, 2 warnings
smoke/Playwright .......................... 53 passed
ruff ...................................... passed
mypy ...................................... 203 files, strict
```

Добавлены/расширены:

```text
tests/test_stage1_indexes.py
tests/test_document_card_cache.py
tests/test_fts5_search_backend.py
tests/test_search_sort_api.py
tests/smoke/test_smoke_playwright.py
```

## 6. Артефакты

- [Indexed warm baseline](stage1-index-baseline-warm-2026-11-24.json)
- [Baseline runner](../tools/dds_baseline.py)
- `stage1_db_copy.db` — writable-копия 28 ГБ, schema v17 (локальный staging)
- [Stage 0 baseline](stage0-baseline-2026-11-24.md)

## 7. SLO Stage 1

| Операция | Результат |
|---|---:|
| health | 12–38 ms (API target) |
| card | 32 ms (target), кэш < TTL |
| page text | 9.5 ms (target) |
| warm search | 21 ms single / 119 ms concurrent |
| empty search | 5.11 ms DB; ~330 ms API до Stage 2 |
| broad search | 1.75 s API (`корпус`) |
| 16 concurrent readers | errors 0 |
| golden errors | 0 |

## 8. Готовность к Stage 2

- [x] NOCASE-индекс и миграция v17;
- [x] query plan пустого поиска;
- [x] кэш карточек + invalidation;
- [x] ленивые страницы поиска;
- [x] golden parity 100/100;
- [x] unit/API + smoke green;
- [x] writable staging copy для Stage 2;
- [x] partial-index решение зафиксировано;
- [ ] deploy Stage 1 на target и restart worker (операционное действие).

**Stage 1 закрыт. Stage 2 можно начинать на `stage1_db_copy.db`.**

Перед Stage 2:

1. сделать полный `.backup` staging-копии;
2. проверить свободное место (нужен запас под новый FTS/page_text);
3. зафиксировать 100 golden-запросов как gate;
4. не менять production до acceptance migration.
