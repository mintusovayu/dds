# Аудит конкурентности и состояния UI

## Что проверено

- пулы потоков API/preview/scan;
- SQLite read pool и единственный writer;
- scan start/cancel lock;
- кэш/refresh index-status;
- SSE на множество клиентов;
- рендер/WordIndex одного PDF;
- экспорт имён и конфликт параллельных выгрузок;
- состояние кнопок, ошибок и вкладок в UI.

## Изменения

| Механизм | Было | Стало |
|---|---|---|
| API executor | 4 потока | 32 |
| SQLite read pool | 4 | 16 |
| Preview executor | общий scan | отдельный 16 |
| Index status refresh | каждый запрос считал | single-flight + cache |
| Search | каждый запрос к FTS | TTL-кэш 128/15 с + single-flight |
| WordIndex | двойная сборка при гонке | single-flight |
| Render PNG | двойной рендер при гонке | single-flight |
| Status polling | через API executor/БД | in-memory/direct |
| Кнопки scan | полная перерисовка | partial update + cancel lock |
| Ошибки scan UI | терялись при SSE | кэш + 401/ошибка |
| Вкладки settings | гонки запросов | sequence-token |
| Экспорт имён | 500 при параллелизме | 409 «уже выполняется» |

UI-состояние:

- `_scanHandlersRegistered` — SSE-обработчики не дублируются;
- `_renderedScanStatus` — кнопки меняются только при смене статуса;
- `dds:scan-cancel-requested` — кнопка отмены блокируется до завершения;
- `loadSection` sequence-token — старый ответ не перезаписывает активную вкладку;
- `loadScanErrors` кэширует HTML и обрабатывает 401;
- status bar не форсирует тяжёлый refresh на каждой загрузке; refresh — по клику.

## Нагрузочный тест

200 одновременных запросов, один keep-alive клиент, локальная БД 41 395 docs:

| Endpoint | p50 | p95 | p99 |
|---|---:|---:|---:|
| `/api/scan/status` | 119 мс | 495 мс | 554 мс |
| `/api/index/status` | 179 мс | 629 мс | 811 мс |
| `/api/search?q=process` | **258 мс** | 743 мс | 1045 мс |

До search-кэша тот же тест давал **~12 с p50** для поиска. Одиночный
status-запрос — **~1,2 мс**, поиск — **~2,9 мс**.

Ограничения теста: один uvicorn-процесс, один ПК, синтетический
одновременный всплеск; это не гарантия SLA, а проверка отсутствия
грубых блокировок.

## Остаточные ограничения

1. **Один процесс** — состояние scan/task/event bus/SSE хранится в памяти.
   Горизонтальное масштабирование несколькими uvicorn workers без
   общего хранилища и шины невозможно.
2. **SQLite один writer** — во время скана запись сериализуется; чтения
   идут через WAL, preview вынесен отдельно, но диск общий.
3. **Разные поисковые запросы** не получают кэш; 200 разных запросов
   всё ещё конкурируют за CPU/FTS.
4. **Index refresh** остаётся тяжёлой операцией; автоматический
   `refresh=true` убран с каждой загрузки, но ручной refresh занимает
   scan executor.
5. **Ошибки scan** по-прежнему admin-only; non-admin видит сообщение
   о правах.
6. **Кэш поиска TTL 15 с**; инвалидируется на старте/завершении скана
   и удалении документа, но не при внешнем изменении БД.

## Тесты

- `test_index_status_concurrency.py` — 12 потоков, тяжёлый расчёт один;
- `test_search_cache_concurrency.py` — кэш, single-flight, инвалидация;
- `test_word_index_singleflight.py` — один WordIndex builder;
- `test_render_cache.py` — LRU/байты/single-flight;
- `test_file_names_export.py` — пустая БД, repeat, uncommitted, ошибки,
  параллельный вызов, offline CLI;
- `test_scan_status_fallback.py` — восстановление после рестарта;
- UI проверена headless Playwright: путь, кнопка, результат.
