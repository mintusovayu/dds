# DWG viewer — цикл исправлений 10

Дата: 2026-12-05  
Коммиты: `5120466 fix(dwg): paginate DWG text search by document`, `e2fc8a8 ci: run the full smoke suite`

## 1. DWG text pagination

- `search_documents` группирует FTS по `doc_id` и делает offset по документам;
- `MIN(rank)` вместо запрещённого агрегатного `bm25()`;
- отдельный запрос hits только для выбранной страницы;
- точный `total` документов;
- UI DWG-страницы показывает `DWG · layout · handle`;
- terms объединяются.

## 2. CI

`smoke-dwg` job теперь запускает **весь** `tests/smoke/`, а не только
`test_dwg_viewer.py`. Локально это 111 smoke-тестов; CI-гейт станет
полным, когда workflow попадёт в origin/main.

## 3. Проверки

```text
local unit        1424 passed
local smoke       111 passed
Node               17 passed
Rust               12 passed
ruff/mypy          clean
clean worktree     1382 passed, 12 skipped
clean smoke        107 passed
bundle             fresh
```

## 4. Переоценка

| Критерий | Цикл 9 | Цикл 10 |
|---|---:|---:|
| Чистота кода | 6.1 | **6.2** |
| Строгость контрактов | 6.8 | **6.8** |
| Архитектура | 7.1 | **7.1** |
| Алгоритмы | 6.8 | **6.8** |
| Полнота | 7.2 | **7.2** |
| Тесты | 7.4 | **7.5** |
| CI | 5.0 | **5.5** |
| Delivery | 2.5 | **2.5** |

## 5. Остаток

- `_merge_dwg` total остаётся приблизительным.
- Delivery: push/origin/main/CI.
- Table/hatch/font fidelity.
- Corpus-fidelity harness.
- Target на 1.2.41 не передеплоен после новых коммитов.
