# Расширенное тестирование: сеть, очереди, блокировки, воркеры

Дата: 2026-11-23 (Asia/Anadyr)

## 1. Область и ограничения

Проверены:

- HTTP/API и SSE;
- шина событий, очереди подписчиков и scan-команды;
- scan-event журнал;
- SQLite read/write, WAL, конкурентный доступ;
- process-per-task воркеры, timeout, отмена, shutdown;
- блокировки: scan lock, single-flight, instance lock, leader lease;
- smoke/Playwright сетевой слой браузера;
- целевой узел `192.168.0.151:8000`.

Ограничения:

- RD `/run/media/amin/Shared/РД` на тестовой машине не смонтирован;
- полное сканирование боевого РД не запускалось;
- нагрузочные сценарии выполнялись на временных БД и синтетических
  SSE-событиях;
- целевой узел тестировался в режиме read-only, без restart и без
  полного сканирования.

## 2. Базовые проверки

```text
unit/API .................................. 1023 passed, 1 skipped, 2 warnings
smoke/Playwright ........................... 48 passed
ruff ...................................... passed
mypy ...................................... 202 files, strict
lint-imports .............................. 5 contracts kept, 0 broken
```

Целевые наборы:

```text
network/SSE/queue/worker .................. 79 passed, 1 skipped
security/auth/compression/observability ... 97 passed
supervisor/locks/render ................... 30 passed
```

## 3. Сеть: целевой узел

### 3.1 Одиночные запросы

```text
/healthz                       200   0.003–0.07 s
/api/healthz                   200   0.005 s
/api/system/connection         200   0.035 s
/api/scan/status               200   0.53 s
/api/index/status              200   0.06–0.54 s
  state=unknown
/api/search (первый, холодный) 200   6.23 s
/api/search (повторные)        200   0.016–0.027 s
/api/scan/progress (SSE)       200   0.088 s, scan.snapshot
```

Валидация и границы:

```text
/api/search?sort=bad           422
/api/search?limit=9999         422
/api/database/health (без auth) 401
```

### 3.2 Конкурентные запросы (10 клиентов)

После стабилизации узла:

```text
supervisor /healthz            p50  14.8 ms, p95 17.0 ms
/api/healthz                   p50  14.0 ms, p95 15.7 ms
/api/system/connection         p50  25.7 ms, p95 26.1 ms
/api/index/status              p50  20.6 ms, p95 22.0 ms
/api/scan/status (изолированно) p50 5029.8 ms, 10/10 OK
/api/search                    p50 450.3 ms, 10/10 OK
```

При 20 одновременных `/api/scan/status`:

```text
14/20 успешно, 6 timeout (10 s)
```

Это не сетевая потеря: запросы сериализовались в event loop.

### 3.3 Всплеск health-проверок

40 одновременных `/healthz`:

```text
p50    12.1 ms
p95  1036.5 ms
max  1038.3 ms
```

Причина: у supervisor `ThreadingHTTPServer` стандартный accept backlog 5,
из-за чего часть TCP-соединений попадала на ~1 s retry.

## 4. Найденные дефекты

### D1. `/api/scan/status` блокировал event loop

`secondary_recovery_required()` вызывает `has_pending_documents()` и
читает `documents` синхронно **в event loop** на каждый polling.
При 10 клиентах:

```text
10 × ~0.5 s ≈ 5 s для всех
```

Это объясняет timeouts при 20 клиентах и деградацию соседних
запросов.

Исправлено:

- `get_scan_status` и `secondary_recovery_required` вынесены в
  `api_executor`;
- результат `secondary_recovery_required` кэшируется на 5 секунд;
- доступ к кэшу защищён `threading.Lock` (single-flight);
- кэш инвалидируется перед/после вторичного скана.

Проверка локально:

```text
10 запросов, api_executor=4, задержка 0.2+0.2 s:
elapsed             1.002 s
event-loop heartbeat 50 тиков
```

Event loop оставался отзывчивым; без offload он был бы занят ~2 s.

### D2. Accept backlog supervisor

Исправлено:

```python
request_queue_size = 128
```

Вместо стандартных 5.

### D3. Ложное «нет связи» статус-бара

Уже исправлено ранее:

- автоматический `/api/index/status?refresh=true` убран;
- `unknown` показывается как «состояние не рассчитано — нажмите»;
- ошибка endpoint больше не маскируется под потерю сети.

### D4. Тяжёлый `/api/database/health`

На целевом старом процессе:

```text
/api/database/health       >20 s
/api/database/health?deep  >20 s
/api/diagnostics           >20 s
/api/system/metrics        >20 s
```

Исправлено локально:

- быстрый health не считает `page_text`, `fts_rows`, `native_files`;
- active/original дедуплицируются;
- клиент имеет 30-секундный timeout и показывает ошибку вместо
  вечной загрузки.

## 5. SSE / fan-out

`tools/sse_load_test.py`:

```text
120 клиентов, 15 событий:
  connect 0.614 s, errors 0, 16 событий каждому

300 клиентов, 20 событий:
  connect 1.444 s, errors 0, 21 событие каждому

500 клиентов, 10 событий:
  connect 2.364 s, errors 0, 11 событий каждому
```

Все клиенты получили snapshot + все опубликованные события.
Отказов, потерь и зависших соединений нет.

## 6. Шина событий и backpressure

Сценарии:

```text
Медленный + быстрый подписчик, 300 событий:
  быстрый получил       300
  очередь медленного    100
  dropped_total         200
  ошибок                  0

Переполнение основной очереди (max=10):
  доставлено              10
  dropped_events_total   990
  исключений               0

8 потоков × 500 событий:
  получено              4000
  elapsed              0.076 s
  dropped                  0
```

Вывод: изоляция медленного подписчика работает; потери при
переполнении — штатный backpressure, счётчики доступны. Для
SSE-клиентов потеря возможна при всплеске >100 событий на
медленном соединении; это ограничение очереди, а не утечка.

## 7. Очереди scan-команд и событий

```text
scan_commands: 400 enqueue / 400 claim / 400 unique, errors 0, 0.018 s
scan_events:   800 append / 800 fetch / 800 unique, errors 0, 0.042 s
```

## 8. SQLite и блокировки

Временная БД, WAL:

```text
8 reader threads × 200 запросов = 1600 reads
4 writer threads × 50 записей   = 200 writes
elapsed                          0.034 s
errors                           0
PRAGMA integrity_check           ok
```

Дополнительно прошли:

```text
test_instance_lock
test_leader_lease
test_index_status_concurrency
test_search_cache_concurrency
test_word_index_singleflight
```

## 9. Воркеры и отмена

Прошли:

```text
test_process_task_runner
test_process_runner_timeout
test_process_control
test_scan_pipeline_cancellation
test_scan_worker_e2e
test_scan_worker_supervisor
test_background_resilience
test_workers_guard
```

Покрыты:

- timeout процесса;
- SIGTERM → SIGKILL;
- зависший worker;
- отмена до/во время скана;
- shutdown с активными задачами;
- восстановление после timeout;
- изоляция batch/interactive семафоров.

## 10. Что требует действий на целевом узле

Текущий процесс `192.168.0.151` ещё работает со старым backend:

- `/api/scan/status` при конкуренции сериализуется;
- `/api/database/health` всё ещё не отвечает.

Статический JS может обновиться после перезагрузки страницы, но
backend-исправления вступят в силу только после restart application
worker.

После restart повторить:

```text
10 параллельных GET /api/scan/status
GET /api/database/health  (admin)
GET /api/system/metrics   (admin)
GET /api/index/status     (без refresh)
```

Ожидаемо:

- scan status не сериализуется и не таймаутит;
- database health отвечает быстро;
- event loop остаётся отзывчивым.

## 11. Итог

- 1023 unit/API passed, 1 skipped;
- 48 smoke passed;
- 79 targeted network/queue/worker passed, 1 skipped;
- 500 SSE-клиентов без ошибок;
- queue/storage/SQLite stress без ошибок;
- найдено и исправлено 3 сетевых/конкурентных дефекта
  (scan status blocking, DB health, supervisor backlog);
- на целевом узле требуется redeploy/restart backend.
