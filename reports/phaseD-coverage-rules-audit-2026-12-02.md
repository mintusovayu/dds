# Phase D: аудит покрытия и правил

Дата: 2026-12-02
Версия: 1.1.87

## 1. Профильные тесты Phase D

```text
test_phaseD_data_performance.py        3
test_query_plans.py                    3
test_fts5_search_backend.py           27
test_sqlite_index_writer.py           16
test_index_status_service.py          14
test_index_status_concurrency.py       2
test_tag_cards.py                      8
test_search_role_filter.py             5
test_external_fts_migration.py         1
```

Итого: **79** тестов, связанных с Phase D.

## 2. Покрытие модулей Phase D

Полный прогон (unit, branch):

```text
line coverage ................ 80.96%
branch coverage .............. 68.58%
```

| Модуль | Cover |
|---|---:|
| `metadata_filter_query_builder.py` | 77% |
| `database.py` | 93% |
| `fts5_search_backend.py` | 81% |
| `sqlite_index_writer.py` | 87% |
| `sqlite_tag_repository.py` | 88% |

Выбранный Phase D-набор: **88%** (971 statements, 84 missed).

## 3. Что защищено

| Правило | Проверка | Вердикт |
|---|---|---|
| FTS count/page split | `test_query_plans` | 🟢 |
| FTS candidate cap | код + query tests | 🟡 |
| Tag filter через tag_evidence | `test_phaseD_data_performance` | 🟢 |
| Tag index `(tag,doc_id)` | query-plan test | 🟢 |
| Tag rebuild streaming | `iter_rows` test | 🟢 |
| Startup presence probes | `test_phaseD_data_performance` | 🟢 |
| Deletion tag cleanup | `test_sqlite_index_writer` | 🟢 |
| Module budgets | `test_architecture_rules` | 🟢 |
| Coverage gate | CI + tool | 🟡 |

## 4. Пробелы

1. **D-04 не реализован:** `page_text.normalized_text` остаётся;
   contentless FTS migration отсутствует.
2. **D-01 не doc-level FTS:** candidate cap не тестируется на
   исчерпание candidate/deep pagination.
3. **Нет performance benchmark для tag_evidence** на 154k docs;
   проверяется только query plan.
4. **D-03:** streaming rows есть, но evidence/relations всё ещё
   накапливаются в памяти; RAM-бюджет не тестируется.
5. **D-05:** presence probes покрыты unit-тестом, но нет теста
   на реальной 17 ГБ копии.
6. **Coverage gate branch 68%** ниже цели 75%; gate не отражает
   целевой уровень.
7. **D-04 migration** не имеет rollback/теста на копии.

## 5. Вердикт

Phase D:
- D-02/D-03/D-05/D-06 — покрыты;
- D-01 — частично (candidate cap);
- D-04 — не реализован;
- правила FTS/tag/deletion — работают;
- performance regression gate — частичный (query plan, без
  production benchmark).

**Phase D не завершена; к Phase E переходить рано.**
