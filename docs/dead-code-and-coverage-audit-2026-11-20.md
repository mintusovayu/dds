# Dead code and coverage audit

Дата: 2026-11-20
Режим: инспекция + точечные тесты и удаление подтверждённого мёртвого кода.

## Baseline и результат

| Метрика | Было | Стало |
|---|---:|---:|
| unit/API | 608 | 618 |
| smoke | 20 | 20 |
| coverage | 71 % | 75 % |
| mypy | 160 файлов | 160 файлов |
| lint-imports | 5 контрактов | 5 контрактов |

## Удалённый мёртвый код

- `database_backup._zstd_compress` — не использовался после перехода
  на `.xz`.
- `ScanOrchestrator._get_indexed_documents` — после выноса
  `SecondaryScanService` остался без вызовов.
- `ScanOrchestrator._calculate_index_status` — совместимый делегат
  без потребителей.
- `ScanOrchestrator._calculate_index_status` — совместимый делегат
  без потребителей.
- `ScanPipeline._log_buffer_loss`, `_handle_buffer_loss`,
  `_record_scan_errors`, `_hash_single_file` — заменены
  `BufferLossHandler`, `FileHashService` и `ExtractWorker`.
- `app.js`: неиспользуемые aliases `_setScanBar`, `_scanCounters`,
  `updateScanStatusHint`, `_watchScanAfterCompletion`.

## Оставшиеся кандидаты и решение

| Кандидат | Решение |
|---|---|
| `ModuleConfig.get_str/get_bool/get_int` | публичный API модулей, оставлен |
| `ScanProgressTracker.get_stuck_processes_count` | диагностический API, оставлен |
| `HighlightsRequest._validate_term_shape` | Pydantic-validator, используется неявно |
| endpoint-функции без прямых ссылок | FastAPI routes, не мёртвые |

Статический поиск не ссылается на FastAPI endpoint names, поэтому
они проверялись вручную.

## Покрытые тестами области

Добавлены:

- `test_bootstrap_helpers.py` — auth/auto-login, DocumentCache,
  ReferenceDataInitializer, DatabaseMaintenanceService,
  bind_app_state;
- `test_event_and_http.py` — event bus, HTTP middleware,
  redirect handler;
- `test_bootstrap_lifecycle.py` — startup/shutdown;
- тест трансляции ошибок записи в `IndexWriteError`;
- архитектурный тест запрета `sqlite3` в application.

## Режимы проверки

```text
pytest tests --ignore=tests/smoke --ignore=tests/benchmarks   825 passed
pytest tests/smoke/                                          20 passed
pytest tests                                                  845 passed
pytest tests/benchmarks/bench_fast.py                        6 passed
ruff check                                                    passed
mypy                                                          160 files
lint-imports                                                  5 kept, 0 broken
verify_docs_consistency                                       Errors: 0
compileall                                                    passed
git diff --check                                              passed
ruff format --check                                           passed (231 files formatted)
```

`ruff format --check` теперь проходит; массовое форматирование применено.

## Быстрые бенчмарки

```text
test_highlights_500_words    median ~426 µs
test_build_word_index_small  median ~895 µs
test_fork_latency            median ~24.5 ms
test_search_query            median ~104 ms
test_render_page_a4          median ~125 ms
test_render_page_a1          median ~193 ms
```

## Вывод

Новых мёртвых модулей не обнаружено. Оставшиеся «нереферenced»
имена — публичные API, diagnostics, Pydantic validators или
FastAPI routes. Дальнейшее удаление без анализа внешних модулей
рискованно.

Главный оставшийся пробел — не мёртвый код, а покрытие
низкоуровневых bootstrap/error веток; текущее покрытие 75 %.
