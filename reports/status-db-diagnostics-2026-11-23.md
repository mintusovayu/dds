# Диагностика статус-бара и настроек БД

Дата: 2026-11-23

## 1. Наблюдаемая картина

На целевом узле `192.168.0.151:8000`:

```text
Связь: отлично 24 мс
Сканирование: нет связи с сервером
Поиск: работает
Настройки → База данных: не загружается
```

## 2. Измерения

Публичные endpoints:

```text
/healthz                       200   0.003 s
/api/system/connection         200   0.040 s
/api/scan/status               200   0.53 s
  phase=secondary, status=completed,
  total_files=154060, processed_files=154060
/api/index/status              200   0.54 s
  state=unknown
/api/index/status?refresh=true  >60 s (timeout)
```

С административной сессией:

```text
/api/settings                  200   0.04 s
/api/scan/errors/stats         200   2.54 s
/api/database/health            >20 s (timeout)
/api/database/health?deep=true  >20 s (timeout)
/api/diagnostics                >20 s (timeout)
/api/system/metrics             >20 s (timeout)
/api/system/alerts              >20 s (timeout)
```

После этих запросов `/api/healthz` worker-процесса также перестал
отвечать.

## 3. Причина

### 3.1 Ложное «нет связи»

После старта кэш `IndexStatus` пуст. `/api/index/status` возвращает
`state=unknown`. Фронтенд автоматически запускал
`/api/index/status?refresh=true`.

Этот refresh:

- обходит весь каталог РД;
- на целевом узле это **154 060 файлов**;
- занимает больше минуты;
- имеет серверный timeout 600 с.

Браузер/сеть не получали ответ, `fetch().catch()` показывал
«Сканирование: нет связи с сервером», хотя `/healthz` и поиск
работали.

### 3.2 Настройки БД

`DatabaseMaintenanceService.health()`:

- инспектировал активную и исходную БД;
- в normal-режиме это один и тот же файл;
- в быстром режиме (`deep=false`) всё равно выполнял
  `COUNT(*)` по `page_text`, `text_index_fts`,
  `document_native_files`.

На большой БД это дорогие запросы, дважды на один и тот же файл.
Они занимали потоки `api_executor`/GIL, из-за чего подвисали
`/api/database/health`, `/api/diagnostics`, `/api/system/metrics`,
а затем и worker `/api/healthz`.

## 4. Исправления

### Статус-бар

- убран автоматический `refresh=true` при `unknown`;
- показывается нейтральное:
  `Индекс: состояние не рассчитано — нажмите`;
- пересчёт остаётся по клику на статус;
- ошибка `/api/index/status` больше не называется «нет связи»;
- SSE fallback после ошибки не запускает тяжёлый refresh.

### Настройки БД

- `deep=false` больше не считает `page_text`, `fts_rows`,
  `native_files`; они остаются в `deep=true`;
- активная и исходная БД дедуплицируются по resolved path;
- на клиенте добавлен timeout 30 с;
- при открытии раздела показывается «Проверка БД…»;
- ошибка полной проверки показывается в панели.

## 5. Тесты

```text
unit/API .................................. 1020 passed, 1 skipped, 2 warnings
smoke ..................................... 48 passed
ruff ...................................... passed
mypy ...................................... 202 files, strict
```

Добавлены проверки:

```text
test_fast_inspect_skips_expensive_table_counts
test_database_maintenance_health_deduplicates_same_path
test_statusbar_does_not_auto_refresh_heavy_index
```

## 6. Что требуется на целевом узле

Изменения backend-кода вступят в силу только после перезапуска
application worker. Статический JS/CSS обновится после перезагрузки
страницы, но endpoint `/api/database/health` обслуживается старым
процессом до restart.

После restart проверить:

```text
GET /api/index/status
GET /api/database/health       (под admin)
GET /api/system/metrics        (под admin)
```

Все три должны отвечать без `refresh=true`.
