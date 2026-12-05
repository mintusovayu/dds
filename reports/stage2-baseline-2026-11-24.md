# Stage 2: external-content FTS5 и готовность к Stage 3

Дата: 2026-11-24
Статус: **staging completed — ready for Stage 3**

## 1. Что построено

Новая staging-БД:

```text
stage2_db.db
schema_version = 18
page_text: doc_id, page_number, text_content, normalized_text
text_index_fts:
  fts5(doc_id UNINDEXED, page_number UNINDEXED,
       text_content UNINDEXED, normalized_text)
  content='page_text'
  content_rowid='rowid'
  detail=full
```

Свойства:

- исходный текст — один раз в `page_text`;
- нормализованный текст — один раз в `page_text`;
- FTS хранит индекс только по `normalized_text`;
- `doc_id/page_number/text_content` в FTS `UNINDEXED`;
- триггеры `page_text_ai/ad/au` синхронизируют FTS;
- `text_index_page_map` удалён.

## 2. Результат сборки

```text
исходная БД            29 952 757 760 bytes (28 GB)
stage2 БД              16 704 339 968 bytes (16.7 GB)
уменьшение                        44.2%
pages                    2 293 577
fts_rows                 2 293 577
missing normalized                 0
время сборки                  811.9 s
```

Сборка выполнена в отдельный файл `stage2_db.db`; исходная копия
не изменялась.

## 3. Baseline Stage 2

```text
queries             100
errors                0
p50             74.83 ms
p95           1 035.38 ms
max           2 461.77 ms
empty search      4.54 ms
family range      0.01 ms
16 concurrent readers  160 queries, errors 0
```

Сравнение Stage 1 → Stage 2:

| metric | Stage 1 | Stage 2 |
|---|---:|---:|
| p50 | 91.38 ms | 74.83 ms |
| p95 | 1 169.85 ms | 1 035.38 ms |
| max | 3 030.59 ms | 2 461.77 ms |
| empty search | 5.11 ms | 4.54 ms |
| DB size | 29.95 GB | 16.70 GB |

## 4. Golden parity

```text
queries                    100
missing                      0
extra                        0
total-document diffs         0
exact top-10 order          75
same top-1                  90
mean top-10 overlap         89.7%
errors                       0
```

Различия порядка в 25 запросах — следствие того, что старый FTS
индексировал **и original, и normalized**, а новый индексирует только
normalized. Это меняет BM25-оценки, но не общий recall:
`total` совпадает во всех 100 запросах.

Рекомендуемый Gate Stage 3:

```text
top-1 same >= 90%
mean top-10 overlap >= 85%
total diffs == 0
errors == 0
```

## 5. Инструменты

- [build_external_fts_db.py](../tools/build_external_fts_db.py) —
  собрать external FTS в отдельную БД;
- [migrate_external_fts.py](../tools/migrate_external_fts.py) —
  in-place миграция writable-копии (Stage 3 maintenance);
- [Stage 2 baseline](stage2-baseline-2026-11-24.json).

Важное ограничение: первая in-place попытка на 28-ГБ staging-копии
была остановлена из-за роста WAL/нехватки диска. Полная сборка
отдельной БД прошла успешно. Для production cutover использовать
только **builder + backup + swap**, не in-place без отдельного
дискового запаса и репетиции.

## 6. Тесты

```text
unit/API .................................. 1035 passed, 2 warnings
smoke/Playwright .......................... 53 passed
ruff ...................................... passed
mypy ...................................... 205 files, strict
```

Добавлены:

```text
tests/test_external_fts_migration.py
tests/test_external_fts_builder.py
```

Проверяется:

- external FTS создаётся;
- `page_text.normalized_text` заполнен;
- поиск/сниппеты работают через content-таблицу;
- триггеры индексируют новые страницы;
- `text_index_page_map` удалён;
- отдельная сборка БД и читаемость.

## 7. Что ещё НЕ включено (Stage 3)

Staging-БД уже читается текущим поисковым кодом, но **текущий
writer ещё пишет в старую схему FTS** и не должен использоваться
против `stage2_db.db` для записи.

Stage 3 должен:

1. Обновить `CURRENT_SCHEMA_VERSION` до 18.
2. Перевести `_SCHEMA_PAGE_TEXT`/`_SCHEMA_TEXT_INDEX_FTS` на
   normalized + external content.
3. Убрать прямые `INSERT/DELETE text_index_fts` и
   `text_index_page_map` из writer; писать `page_text` и полагаться
   на триггеры.
4. Перевести query 2 (`fts.text_content`) на
   `page_text.text_content` join по rowid.
5. Прогнать golden gate и smoke на target/staging.
6. Выполнить cutover с backup и rollback.

## 8. Готовность к Stage 3

- [x] external FTS построен на полной 28-ГБ БД;
- [x] размер уменьшен на 44.2%;
- [x] missing normalized = 0;
- [x] golden total parity 100/100;
- [x] top-1 90%, top-10 overlap 89.7%;
- [x] миграционный и builder tools;
- [x] тесты;
- [x] старая БД не изменялась;
- [ ] runtime writer/search переключить на schema v18 — это Stage 3.

**Stage 2 закрыт. Можно переходить к Stage 3.**
