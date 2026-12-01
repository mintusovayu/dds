# DDS: универсальность, Windows Server и лёгкость

Дата: 2026-11-23
Разработка: Linux Garuda Sway
Целевая эксплуатация: Windows Server
Основные критерии:

1. запуск на разном железе и ОС;
2. минимальные зависимости;
3. лёгкость;
4. управляемость через `config.json`;
5. удалённая работа разработчика через RDP.

## 1. Итоговая оценка

| Критерий | Оценка | Комментарий |
|---|---:|---|
| Функциональность | 8/10 | поиск, сканирование, backup/restore работают |
| Универсальность кода | 5/10 | Python/PyMuPDF/SQLite, но есть Unix-only места |
| Windows Server | **2/10** | нет service, lock, render, проверки путей |
| Лёгкость runtime | 6/10 | без Node/БД-сервера, но тяжёлый PyMuPDF и многопроцессность |
| Конфигурируемость | 5/10 | не все параметры в config |
| Обновляемость | 3/10 | нет versioned deploy/rollback |
| Промышленная готовность | **3–4/10** | pilot на Linux, не production Windows |

**Вывод:** архитектура DDS в целом переносима, но текущая
эксплуатационная обвязка — нет. Это не «плохое ядро», а
незавершённый слой развёртывания.

## 2. Что уже хорошо для универсальности

- Python 3.12+ и колёса PyMuPDF для Windows/Linux/macOS.
- SQLite + FTS5 встроены, нет отдельного сервера БД.
- Frontend — vanilla JS/CSS, без Node/npm в runtime.
- Нет Docker/systemd как обязательного требования.
- Нет внешних сервисов (Redis, Postgres, Elastic).
- `ProcessTaskRunner` уже выбирает `spawn` вне Linux.
- Пути БД/логов вынесены в `config.json`:
  ```text
  dds_base/
  dds_logs/
  ```
- Основные зависимости runtime:
  ```text
  fastapi
  uvicorn
  pydantic
  jinja2
  python-multipart
  pymupdf
  ```
- Dev-инструменты (pytest, playwright, scipy, mypy) не нужны
  в production.

## 3. Что мешает универсальности

### 3.1. Unix-only render socket

```python
asyncio.start_unix_server(...)       # render_worker.py
asyncio.open_unix_connection(...)    # unix_render_client.py
```

На Windows это не гарантировано. Сейчас без `DDS_RENDER_SOCKET`
приложение рендерит в процессе, но если оператор включит socket,
preview сломается.

Для универсальности:

- Windows: TCP render-worker или только in-process;
- Linux/macOS: Unix socket;
- выбрать адаптер по `os.name`/`sys.platform`.

### 3.2. Leader lock

```python
try:
    import fcntl
except ImportError:
    fcntl = None
```

На Windows `fcntl=None` → **любой процесс считается лидером**.
Два экземпляра DDS могут одновременно писать в SQLite.

Нужен:

- `msvcrt.locking`/named mutex на Windows;
- `fcntl.flock` на Unix;
- общий интерфейс `IInstanceLock`.

### 3.3. Процессное дерево

Supervisor останавливает application worker, но дочерние:

```text
scan-worker
extraction workers
render-worker
```

на Windows не обязаны завершаться вместе с родителем.
Для restore/update нужно:

- Windows Job Object;
- Unix process group;
- единый `terminate_tree()`.

### 3.4. Сервис и RDP

Сейчас production-запуск описан только для systemd/Docker.
На Windows:

- RDP-сессия — не сервис;
- logoff завершает процесс;
- нет автозапуска после перезагрузки;
- нет службы для обновления/остановки.

Нужен Windows Service (NSSM/WinSW) или Scheduled Task
«At startup» + скрипты stop/start/update.

### 3.5. Относительные пути

`config.json` использует:

```text
dds_base/...
dds_logs
docs/Реестр TQR...
dds_modules
```

Если Windows Service стартует из `C:\Windows\System32`,
относительные пути разрешатся неверно.

Нужно:

- разрешать пути относительно **каталога config.json**;
- либо требовать absolute paths;
- либо `WorkingDirectory=C:\DDS` в сервисе.

### 3.6. Длинные пути

В текущей БД:

```text
max length(file_path) = 327
```

Windows default `MAX_PATH=260`.

Нужны:

- `LongPathsEnabled`;
- `\\?\` префикс;
- или короткие UNC-пути.

### 3.7. Windows CI отсутствует

CI:

```text
bench.yml       → self-hosted Linux
bench-slow.yml  → self-hosted Linux
smoke.yml       → ubuntu-latest
```

Windows-сценарии не проверяются.

## 4. Лёгкость и зависимости

### 4.1. Что не является runtime-зависимостями

Текущий `.venv` — **538 МБ**, но в нём:

```text
playwright   ~140 МБ
scipy/numpy  ~110 МБ
pymupdf       64 МБ
mypy/ruff/pytest/coverage и др.
```

Это dev-окружение, а не production-размер.

Runtime-набор существенно меньше, но всё равно включает:

- PyMuPDF (нативный PDF-движок);
- FastAPI/Pydantic/Starlette;
- uvicorn;
- Jinja2;
- python-multipart.

### 4.2. Что можно уменьшить

1. Не ставить `requirements-dev.txt` на production.
2. Использовать `uvicorn` без `[standard]` на Windows,
   если `uvloop`/`httptools` не нужны.
3. Не включать Playwright/scipy/numpy в production.
4. Собирать отдельный runtime-venv и фиксировать lock-файл.
5. Поставлять `.zip` релиза без `.venv`; установка через
   bootstrap-скрипт.

### 4.3. Что тяжело, но необходимо

- PyMuPDF — основной вес и основной источник PDF-логики.
- Pydantic/FastAPI — вес веб-слоя.
- SQLite — встроен.

Радикально «лёгким» DDS станет только при отказе от PyMuPDF
или FastAPI, что нецелесообразно.

## 5. Многопроцессность и слабое железо

Сейчас:

```text
SCAN_EXTRACT_WORKERS = 12
SCAN_HASH_WORKERS    = 16
SCAN_EXECUTOR_MAX_WORKERS = 32
```

Минимальные требования в docs: 2 ядра/8 ГБ, но 12 extract-процессов
на 2 ядрах — переподписка.

Для универсальности нужен режим `auto`:

```text
workers = min(config, f(cpu_count, RAM))
```

и профили:

```text
lite     — 1 процесс, без supervisor/queue/render
managed  — supervisor + scan-worker
server   — текущий режим
```

`--direct` уже есть, но он не оформлен как поддерживаемый
production-профиль.

## 6. Сценарии на Windows Server + RDP

| Сценарий | Сейчас | Нужно |
|---|---|---|
| Запуск после reboot | нет | Windows Service/autostart |
| Запуск из RDP | работает в сессии | service вне сессии |
| RDP disconnect | обычно жив | не гарантировано |
| RDP logoff | процесс завершается | service |
| Обновление `.py`/`.venv` | файлы заняты | stop service + versioned deploy |
| Смена `db_path` | restart вручную | stop/move/start |
| Смена `log_directory` | restart вручную | stop/start |
| Backup | работает | retention/offsite |
| Restore | риск блокировки | kill process tree + sidecars |
| Corruption | recovery | runbook |
| Два экземпляра | leader lock сломан | Windows lock |
| Render | Unix socket | TCP/off |
| Длинные пути | >260 | LongPathsEnabled |
| Firewall/TLS | нет | firewall + reverse proxy |

## 7. Что считать «универсальным запуском»

Минимальный переносимый контракт:

```text
1. Python 3.12+ установлен.
2. Есть config.json с absolute/relative-to-config путями.
3. dds_base/ и dds_logs/ доступны на запись.
4. RD доступен сервисной учётке.
5. Один экземпляр DDS.
6. Запуск:
   python run.py --config <absolute path>
7. Остановка:
   service stop / Ctrl+C / SIGTERM.
8. Обновление:
   stop → backup → versioned deploy → start.
```

Сейчас пункты 3–8 не оформлены как единый контракт.

## 8. Рекомендуемая архитектура

### Слой платформы

```text
platform/
  paths.py       — resolve relative to config
  lock.py        — fcntl / msvcrt
  process.py     — job object / process group
  service.py     — systemd / Windows Service / launchd
  render.py      — Unix socket / TCP / in-process
  config.py      — schema/validation
```

### Режимы запуска

```text
lite     — один процесс, без supervisor
managed  — supervisor + scan-worker
service  — managed + OS service wrapper
```

### Конфигурация

```json
{
  "runtime": {
    "profile": "auto",
    "max_workers": "auto",
    "render": "auto"
  }
}
```

## 9. Приоритеты

### P0 — без этого нет Windows production

1. Windows Service/autostart.
2. Windows leader lock.
3. Process tree termination.
4. Restore sidecars + full stop.
5. Absolute/root-relative config paths.
6. Long paths.
7. Windows smoke/VM.

### P1 — универсальность

1. Render adapter (Unix/TCP/in-process).
2. `lite`/`managed` profiles.
3. Adaptive workers.
4. Config schema/validation.
5. Runtime-only packaging.

### P2 — удобство

1. Versioned deploy/rollback.
2. Windows Event Log.
3. Health/metrics for service monitoring.
4. Firewall/TLS automation.

## 10. Итог

DDS **не является тяжёлым монолитом**: SQLite, vanilla JS и
Python-стек разумны. Но текущая обвязка ориентирована на Linux
и ручной запуск.

Для заявленной универсальности нужно:

- отделить **ядро** от **платформенных адаптеров**;
- сделать Windows Service и lock;
- убрать обязательность Unix socket;
- разрешать пути от config, а не от cwd;
- добавить `lite`-профиль;
- перестать смешивать dev- и runtime-окружение;
- проверить Windows в CI/VM.

**Сейчас:** pilot на Linux — да; универсальный Windows production —
нет. После P0 можно говорить об ограниченной промышленной
эксплуатации, после P1 — о действительно переносимой системе.
