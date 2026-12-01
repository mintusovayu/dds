# Аудит тестов DDS — 2026-11-19

## Инвентаризация

- test-файлов: 51;
- test-функций: 417;
- parametrized-кейсов: **503**;
- smoke-сценариев: **19**;
- skipped/xfail: 0;
- полный unit-прогон: ~17 с;
- smoke: ~11 с.

## Проверка дублей

Проверены:

- совпадение имён тестов;
- тесты одного production-метода на разных уровнях;
- тесты, дублирующие savepoint/commit-поведение;
- тесты старых миграций;
- тесты timeout/SIGKILL.

Подтверждённых дублей не найдено. Похожие пары оставлены
осознанно:

| Пара | Почему не дубль |
|---|---|
| `test_sqlite_savepoint.py` ↔ `test_sqlite_index_writer.py` | первый проверяет низкоуровневый `execute_write_batched_documents`, второй — интеграцию writer |
| `test_process_task_runner.py` ↔ `test_process_runner_timeout.py` | базовые сценарии vs SIGTERM/SIGKILL/timeout |
| `test_index_plan_builder.py` ↔ `test_index_plan_files.py` | mock-extractor vs реальные PDF |
| `test_fts5_match_builder.py` ↔ `test_query_tokenizer.py` | сборка MATCH vs токенизация |
| `test_page_text_migration.py` ↔ `test_scan_metrics_repository.py` | разные исторические миграции |

**Удалено: 0 тестов.** Удалять рабочие проверки ради сокращения
количества было бы неправильно: все они покрывают разные ветки или
уровни.

## Добавленные тесты

- `test_document_name_parser.py`:
  - legacy `parse_file_name()`;
  - суффикс `_TRANSLATION1`;
  - compound-имя.
- `test_document_relations.py`:
  - registry source;
  - API 200/404;
  - API alias `family.as`;
  - incremental после добавления новых документов;
  - идемпотентность incremental;
  - невалидные имена не создают pending.
- `test_relation_refresh_watcher.py`:
  - watcher вызывает incremental;
  - pending снимается;
  - отмена задачи.
- `test_tqr_reference_extractor.py`:
  - References;
  - несколько кодов;
  - `、`;
  - fallback/дедупликация.
- smoke `test_document_card_engineer_metadata`:
  - имя файла в шапке;
  - отсутствие ID/хеша/даты индексирования;
  - дата `ДД.ММ.ГГГГ`;
  - прозрачный фон карточки.

## Покрытие

```
TOTAL                                 6330  2277   64%
document_relation_service.py            214     9   96%
file_name_parser.py                      58     1   98%
tqr_reference_extractor.py               24     1   96%
database.py                             129     6   95%
```

Полные 100% по всему проекту не являются целью: часть кода —
CLI, миграции, инфраструктурные адаптеры и ветки аварийного
завершения, которые дороже и рискованнее тестировать в unit-среде.

## Приоритетные непокрытые зоны

1. PDF-fallback TQR без `page_text`.
2. Реальная AS/FD-индексация на целевой БД.
3. Research registry/text на 100–150 TQR.
4. Ручная модерация связей.
5. Live-обновление уже открытой карточки.
6. Многопроцессный режим/горизонтальное масштабирование.

## Итог

Тестовый набор большой, но не раздутый: 503 unit/API-кейса и
19 smoke за ~28 секунд. Дублирующихся или устаревших тестов,
которые можно безопасно удалить, не выявлено. Добавлены тесты на
все последние изменения: parser, relation incremental, watcher,
API-контракт, метаданные и тему карточки.
