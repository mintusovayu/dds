# DDS: архитектурный аудит и поиск узких мест

Дата: 2026-11-21
Область: `dds_core`, `dds_web`, runtime, БД, поиск, render, scan, SSE.

## 1. Метод

Проведено:

- статический обзор слоёв и composition root;
- проверка import-контрактов (`lint-imports`);
- полный прогон тестов;
- профильные замеры HTTP и прямого FTS;
- замеры частых поисковых запросов;
- нагрузка 500 SSE;
- реальный e2e scan на отдельной БД;
- проверка render через Unix socket.

## 2. Архитектура

Слои:

```text
dds_web (FastAPI, Jinja2, JS)
    ↓
dds_core.application
    ↓
dds_core.domain
    ↑
dds_core.infrastructure (SQLite, PyMuPDF, процессы)
```

Composition root:

- `dds_web/bootstrap/*`;
- `dds_web/lifespan.py`;
- `dds_web/bootstrap/scan_worker.py` — второй composition root.

Runtime сейчас:

```text
web process(es)
  ├── api_executor        32
  ├── scan_executor       32
  ├── preview_executor    16
  ├── SQLite read pool    16
  ├── auth.sqlite
  ├── scan_events.sqlite
  └── scan_events relay → sse_event_bus

scan-worker
  ├── scan_commands.sqlite
  ├── scan_events.sqlite
  └── extraction process pool 8–12

render-worker
  └── Unix socket → PyMuPDF
```

## 3. Проверки

```text
full tests ........ 980 passed
unit/API .......... 942 passed
smoke ............. 20 passed
coverage .......... 81 %
ruff .............. passed
mypy .............. 192 files, strict
import-linter ..... 5/5 kept
docs checks ....... 0 errors
```

Добавленное исключение:

```text
dds_web.bootstrap.scan_worker -> dds_core.subprocess_tasks.pdf_workers
```

Обосновано тем, что scan_worker — composition root для
`build_index_plan_in_subprocess`.

## 4. Главные результаты замеров

### Поиск

```text
HTTP 1 worker, до оптимизации:  69.7 rps, p50 755 ms
HTTP 1 worker, после search route: 108.3 rps, p50 317 ms
HTTP 1 worker, после SQL-агрегации: 138.7 rps, p50 275 ms
HTTP 1 worker, после enrichment cache: 130.8 rps, p50 266 ms, p95 603 ms
HTTP 1 worker, после SQLite cache 4 МБ: 150.6 rps, p50 243 ms, p95 668 ms
прямой backend, 16 conn, после:  224.1 rps, p50 41 ms
```

4 web-workers до search-оптимизации:

```text
1 worker:  69.7 rps
4 workers: 64.9 rps
4 workers после FTS: 111.4 rps (всё ещё хуже 1 worker)
```

Прироста нет.

### Частые FTS-запросы

```text
монтаж       48 ms,  1312 docs
труба        62 ms,  3606 docs
насос        39 ms,  1698 docs
AS          124 ms,  7789 docs
согласовано 306 ms, 20575 docs
```

### SSE

500 клиентов, 20 событий:

```text
connect:       2.36 s
errors:        0
events/client: 21
```

### Render UDS

```text
HTTP 200, image/png, 6.6 МБ
```

### E2E scan

Отдельный scan-worker на временной БД:

```text
scan.completed
scan.secondary.completed
```

## 5. Узкие места

### P0. FTS: частично устранено

`FTS5SearchBackend._search_and_count`:

- Query 1 выбирает **все совпавшие страницы**;
- `MIN(rank)` и сортировка делаются в Python;
- только потом выбираются `limit` документов;
- для частого слова это десятки тысяч строк.

Следствия:

- «согласовано» — 306 мс;
- «AS» — 124 мс;
- 4 workers не помогают: работают с тем же объёмом чтения/CPU.

Остаточный bottleneck — сам объём FTS-совпадений и сниппеты,
а не Python-группировка.

### P0. Render UDS: кэш добавлен

В render-worker добавлен `DiskRenderCache`:

- ключ `file_hash:page:dpi`;
- атомарная запись через `os.replace`;
- LRU-очистка по общему размеру;
- общий для страниц и thumbnail.

Проверено:

```text
render 150 dpi:  2036 ms → 21.6 ms (cache hit)
thumbnail 96 dpi: 1395 ms → 11.4 ms
```

Для сравнения добавлен UDS-протокол с `file_hash`, чтобы
кэш инвалидировался при переиндексации.

### P0. TQR lazy parse

`TqrResolutionService` всё ещё может парсить PDF при открытии
карточки. CLI `precompute_tqr_resolutions.py` есть, но:

- не запускается по расписанию;
- не встроен в scan finalization;
- массовый пересчёт не выполнен.

500 карточек TQR могут занять preview-пул.

### P1. HTTP search vs backend — enrichment cache добавлен

Добавлен per-worker `SearchEnrichmentCache`:

- TTL 15 с;
- до 5000 записей;
- отдельные LRU для flags и native;
- TTL и LRU покрыты тестами.

Замер (500 поисков, 50 concurrent):

```text
до кэша:  138.7 rps, p50 275 ms, p95 926 ms
после:    130.8 rps, p50 266 ms, p95 603 ms
```

p95 заметно лучше, throughput в пределах шума. Остаточный разрыв
с backend — Pydantic/FastAPI/HTTP-сериализация.

### P1. Кэши per-worker

Кэши:

- search: 128/15 с;
- page text: 500;
- word index: 500;
- render: 64/256 МБ.

Они **не общие** между worker-ами. При 4 worker-ах:

- 4 копии page/word кэшей;
- 4 кэша поиска;
- память умножается;
- cache hit не разделяется.

### P1. DB pool/cache: решение принято

Замеры прямого backend (16 conn):

```text
cache 64 МБ: 222 rps, p50 42 ms, p95 658 ms, RSS 2.4 ГБ
cache 16 МБ: 269 rps, p50 36 ms, p95 522 ms, RSS 1.8 ГБ
cache  4 МБ: 306 rps, p50 35 ms, p95 391 ms, RSS 1.6 ГБ
cache  2 МБ: 301 rps, p50 34 ms, p95 485 ms, RSS 1.5 ГБ
```

При 4 МБ:

```text
pool 8:  319 rps, p50 17 ms, p95 724 ms, RSS 1.1 ГБ
pool 16: 290 rps, p50 37 ms, p95 426 ms, RSS 1.6 ГБ
pool 32: 275 rps, p50 71 ms, p95 310 ms, RSS 2.0 ГБ
```

Решение:

- `DB_CACHE_SIZE_PAGES` снижен с `-65536` (64 МБ) до `-4096` (4 МБ);
- `DB_READ_CONNECTIONS=16` оставлен: компромисс p95/память;
- HTTP после изменения: 150.6 rps, p50 243 ms.

Большой SQLite-кэш на каждый из 16 коннектов давал лишние
~0.8 ГБ RSS и не помогал throughput.

### P1. Multi-worker: фоновые задачи — один владелец

Добавлен `FileLeaderLease`:

- один файл-lease на БД;
- только leader запускает:
  - session cleanup;
  - scan event cleanup;
  - secondary recovery;
  - native refresh;
  - relation refresh;
- follower не дублирует фоновые задачи.

Auto-failover: follower раз в 5 с пытается захватить lease;
после освобождения/смерти leader-а задачи запускаются у follower-а.
Это покрыто тестом `watch_leader`.

Кэши поиска/word/page остаются per-worker.

### P1. SSE relay

500 SSE synthetic прошли, но:

- relay polling 150 мс;
- очередь подписчика 10;
- нет теста на длинном реальном scan;
- нет метрик `subscriber_dropped_total` в UI;
- событие `scan.completed` не закрывает поток сразу для
  успешного primary (ждёт secondary).

### P2. Клиент

- 18 JS + 8 CSS ≈ 676 КБ без bundling/minify;
- нет HTTP compression;
- ответ поиска до 60 КБ;
- render PNG 150 dpi ≈ 0.9 МБ, 300 dpi ≈ 1.4 МБ;
- lazy child rows уже есть;
- thumbnail используется только как fallback 503.

### P2. Startup

4 worker-а — это 4 полных инициализации:

- схема/индексы;
- native refresh;
- relation refresh;
- auth store;
- outbox/journal;
- пулы.

Startup memory/IO растёт линейно.

## 6. Приоритеты

### Сделано

1. **FTS**: Python-агрегация заменена SQL-агрегацией;
   backend 149.9 → 224.1 rps, HTTP 108.3 → 138.7 rps.
2. **Render UDS**: добавлен disk/LRU-кэш и thumbnail;
   повторный рендер 2036 → 21.6 ms.
3. **TQR**: card больше не парсит PDF; offline precompute
   и `DDS_TQR_PRECOMPUTE=1` на scan finalization; выполнен
   контролируемый прогон 2656 документов.

### Затем

4. Кэш flags/native и/или объединение с search-запросом.
5. HTTP compression — реализовано (GZip для JSON/статики, SSE исключён).
6. Измерить RSS при pool 16/32 и выбрать оптимум.
7. Общий кэш/метрики для 4 workers либо оставить 1 worker.
8. SSE-тест на реальном длинном scan.

### Позже

9. Фоновые задачи — один владелец (сделано, без auto-failover).
10. Оптимизировать startup multi-worker.
11. Ограничить/кэшировать TQR PDF-layout.

## 6.1. Устранённый инженерный долг

- auth startup больше не печатает ложные «Пользователь уже существует»
  для shared store;
- `ScanEventJournal` переживает ошибку append;
- `ScanEventRelay` переживает ошибку БД и продолжает polling;
- bundle получил `--check` и тест актуальности;
- `main.html` грузит 2 скрипта вместо 18;
- side-store/cache/backup исключены из git;
- leader lease с auto-failover;
- static cache headers и gzip.

## 7. Итоговое решение

После FTS-агрегации, UDS-кэша, TQR offline, SQLite cache,
gzip, leader lease и frontend bundle оставшиеся известные
точки имеют **низкий ROI** для текущего профиля:

- FTS для очень частых слов всё ещё 300–350 мс;
- HTTP/Pydantic даёт разрыв с backend;
- 1223 TQR без содержательного ответа — это качество данных,
  а не performance;
- multi-worker не даёт прироста поиска без переработки SQLite/FTS;
- общие межпроцессные кэши требуют внешнего/дополнительного слоя,
  а выигрыш не подтверждён замерами.

Решение: **остановить оптимизацию** на текущем уровне.
Дальнейшие изменения должны быть отдельным продуктом/архитектурным
решением (например, внешний поисковый сервер), а не микрооптимизацией.

## 8. Вывод

Основные ограничения — **не железо**, а:

- FTS materialization/sort;
- отсутствие общего render-кэша;
- TQR lazy parse;
- разрыв HTTP/backend;
- per-worker кэши и фоновые задачи;
- отсутствие длинного SSE-теста.

Текущий поиск: **108 rps**, p50 **317 мс**.
Частые запросы: до **336 мс**.
Render: **6.6 МБ** на страницу без UDS-кэша.
500 SSE synthetic: **0 ошибок**, но нужен реальный длинный scan.
