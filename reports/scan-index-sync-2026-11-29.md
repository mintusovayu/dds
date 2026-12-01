# Синхронизация index refresh и запуска сканирования

Дата: 2026-11-29
Статус: исправлено

## 1. Проблема

Клик по статусу индекса запускает `/api/index/status?refresh=true`
в `scan_executor`, но это состояние не попадало в `/api/scan/status`.

Настройки определяли доступность кнопки только по:

```js
data.status === "running"
```

После завершённого primary scan статус оставался
`completed_with_errors`, поэтому кнопка «Запустить сканирование»
была активна, хотя refresh индекса уже выполнялся.

Backend также не запрещал параллельный запуск сканирования.

## 2. Исправление

### Backend

В `IndexStatusService` добавлен флаг:

```python
is_refreshing()
```

Он выставляется на всё время тяжёлого пересчёта.

В `/api/scan/status` добавлено поле:

```json
"index_refresh_running": true
```

В `/api/scan/start` добавлена проверка:

```text
index refresh идёт → HTTP 409
"Идёт обновление состояния индекса. Дождитесь завершения."
```

### Settings UI

- при `index_refresh_running=true` кнопка запуска сканирования
  отключена;
- вместо неё:
  ```text
  Идёт обновление индекса…
  ```
- добавлен polling `/api/scan/status` каждые 2 секунды, пока
  открыт раздел «Сканирование»;
- при завершении refresh раздел перерисовывается, кнопка снова
  становится доступной.

### Index API

`/api/index/status` теперь возвращает `refreshing`, чтобы клиент
мог различать «нет данных» и «идёт пересчёт».

## 3. Проверка

```text
test_start_scan_rejects_during_index_refresh        passed
test_refreshing_flag_is_set_only_during_calculation passed
test_start_scan_disabled_while_index_refresh        passed
```

Полный прогон:

```text
unit/API .......................... 1082 passed, 1 skipped
smoke/Playwright .................. 60 passed
ruff .............................. passed
mypy .............................. 218 files, strict
```

## 4. Release

```text
dist/dds-1.1.22.zip
SHA-256: 4a90f83a2bd0939acd45d12a6cd02097ea3bbefa30772b0993726d549a38a019
files: 214
verify: OK
```

Release загружен:

```text
D:\doc\DDS_CUTOVER\dds-1.1.22.zip
```

Target онлайн, но `C:\DDS\app` недоступен; production изменится
после ручного deploy.
