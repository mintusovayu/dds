# Контроль качества соединения и скорости ответа

Дата: 2026-11-23

## 1. Что реализовано

- клиентский `ConnectionMonitor`;
- индикатор `#statusbar-connection`;
- ping каждые 15 секунд;
- инструментация fetch;
- учёт HTTP 5xx/сетевых ошибок;
- серверная статистика p50/p95/p99;
- endpoint `/api/system/connection`;
- tooltip с SSE-состоянием;
- документация.

## 2. Клиент

Файл:

```text
dds_web/static/js/connection_monitor.js
```

Классификация:

```text
< 300 мс       отлично
300–999 мс     хорошо
1000–2499 мс   медленно
>= 2500 мс     плохо
> 20% ошибок   плохо
offline        нет сети
```

`window.ConnectionMonitor.getState()` возвращает samples,
requestResults, failures, quality.

## 3. Сервер

`RequestLatencyStats` записывает каждый HTTP-запрос.

```text
GET /api/system/connection
```

возвращает:

```text
samples
errors
error_rate
avg_ms
p50_ms
p95_ms
p99_ms
max_ms
paths (до 20)
```

Метрики доступны без отдельного хранилища, in-memory.

## 4. UI

В статус-баре:

```text
● Связь: отлично · 42 мс
```

Tooltip:

```text
HTTP p50 ...
HTTP p95 ...
Ошибки ...
SSE: подключено/нет
```

## 5. Тесты

Добавлены:

```text
test_request_latency_stats_percentiles
test_request_middleware_records_stats
test_connection_endpoint_without_stats
test_connection_quality_indicator (smoke)
```

Результат:

```text
unit/API .................................. 1013 passed, 2 warnings
smoke ..................................... 42 passed
ruff ...................................... passed
mypy ...................................... 202 files, strict
```

## 6. Проверка

DDS перезапущен с:

```text
DDS_BUILD_HASH=connection-quality-2026-11-23
```

Проверено:

- индикатор виден;
- `ConnectionMonitor.getState()` доступен;
- `/api/system/connection` отвечает;
- ping обновляет индикатор.

## 7. Ограничения

- ping измеряет RTT до `/api/healthz`, не скорость SQL.
- серверные метрики in-memory и сбрасываются при restart.
- индикатор усредняет последние ~12 замеров.
- при очень медленном рендере документа индикатор может
  показывать сеть лучше, чем ощущение пользователя.
