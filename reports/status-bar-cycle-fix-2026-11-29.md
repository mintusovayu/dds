# Статус-бар: устранение циклической смены сообщений

Дата: 2026-11-29
Статус: исправлено

## 1. Симптом

На target каждую секунду сменялись:

```text
Сканирование: нет live-обновлений — проверяю состояние…
Индекс: состояние не рассчитано — нажмите
Сканирование: завершено с ошибками …
```

## 2. Причина

`SSEManager.connect()` при каждом вызове сбрасывал:

```js
this._reconnectAttempts = 0;
```

`onerror → reconnect()` снова вызывал `connect()`, счётчик опять
обнулялся, поэтому экспоненциальная задержка всегда оставалась
`INITIAL_RECONNECT_DELAY_MS` — примерно 1 секунда.

Дополнительно после завершённого скана `_refreshScanAfterSseError()`
показывал состояние индекса, но сам SSE продолжал переподключаться.

## 3. Исправление

1. `_reconnectAttempts` сбрасывается **только в `onopen`**, не в
   `connect()`.
2. Если SSE упал, а `/api/scan/status` уже не `running` и
   `secondary_pending=false`, выполняется:
   ```js
   SSEModule.disconnect();
   updateScanStatusHint(false);
   ```
   То есть цикл переподключений останавливается, статус-бар
   фиксируется на состоянии индекса.

## 4. Проверка

Воспроизведение: Playwright abort `/api/scan/progress*`,
принудительный `startScanMonitoring()`.

До исправления: повторяющиеся сообщения каждую секунду.

После:

```text
transitions = 2
1) Сканирование: нет live-обновлений — проверяю состояние…
2) Индекс: статистика не рассчитана · поиск доступен
```

Далее сообщение не меняется.

Добавлен smoke-тест:

```text
test_sse_error_settles_to_index_status
```

## 5. Тесты

```text
unit/API .......................... 1080 passed, 1 skipped
smoke/Playwright .................. 59 passed
ruff .............................. passed
mypy .............................. 218 files, strict
```

## 6. Release

```text
dist/dds-1.1.20.zip
SHA-256: 98f62224d292cc1d5f654f9debe842b1a24f27b96f401b9827eed676e4b16e44
files: 214
verify: OK
```

Release загружен на target:

```text
D:\doc\DDS_CUTOVER\dds-1.1.20.zip
```

Target онлайн, но `C:\DDS\app` недоступен; production остаётся
на старом release до ручного deploy.
