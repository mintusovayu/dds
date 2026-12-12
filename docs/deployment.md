# Развёртывание и релиз

## Версия

Версия хранится в `dds_core/domain/config.py` (`APP_VERSION`) и
`pyproject.toml`; тест `tests/test_version_consistency.py`.
Каждый релиз — новый SemVer и новый архив.

## Release

```bash
python tools/dds_release.py build --root . --output dist
python tools/dds_release.py verify dist/dds-<version>.zip
```

Архив содержит только runtime: `run.py`, `requirements.txt`,
`config.json.example`, `dds_core`, `dds_web`, `deploy`, DWG sidecar и
`docs/default_references.json`. `testdata`, `tests`, `reports`,
toolchains, `dds_docs`, `assets` и source tools не входят.

## Target deploy

```text
dist/dds-<version>-target-deploy.zip
  DEPLOY.md
  SIDECAR-NOTE.md
  RELEASE-SHA256.txt
  dds-<version>.zip
  target_prepare_windows.ps1
```

Windows parameter в `tools/target_prepare_windows.ps1`:
`ExpectedReleaseSha256`, `ExpectedSidecarSha256`, версия примеров.
Проверка: `unzip -t`, затем deploy/readiness/smoke на target.

## Linux

Рекомендуемый root — `/opt/dds`; Python — `/opt/dds/.venv/bin/python`.

### systemd

`deploy/systemd/dds.service`, `dds-backup.service`, `dds-backup.timer`.
Один writer; supervisor/worker — отдельные процессы.

### nginx

`deploy/nginx/dds.conf`: TLS termination, `X-Real-IP`,
`X-Forwarded-For ""`, WebSocket/SSE без буферизации.
Supervisor слушает loopback; remote только через
`DDS_SUPERVISOR_ALLOW_REMOTE=1`.

## Windows

`deploy/windows/install.ps1` — clean install:
runtime, config, venv, hash admin password, assets, sidecar.
`deploy/windows/dds-service.xml` — WinSW; `dds-backup.ps1`.
Target — `tools/target_prepare_windows.ps1`.

## Config

`config.json` не входит в release. `config.json.example` — шаблон.
`--validate-config` проверяет структуру/пути/секреты.

## Дополнительные параметры ядра

| Параметр | Описание | Значение по умолчанию |
|---|---|---|
| `SCAN_COMMIT_INTERVAL` | Количество документов в одной транзакции при батчевой записи (с `SAVEPOINT`) | `100` |
| `MAX_DOCUMENT_SIZE_MB` | Максимальный размер PDF для индексации | `500` |
| `MAX_DOCUMENT_PAGES` | Максимальное количество страниц PDF | `10000` |
| `DEFAULT_LOG_LEVEL` | Уровень логирования событий | `"INFO"` |
| `DEFAULT_LOG_FILE_PATH` | Путь к файлу лога | `"dds.log"` |
| `LOG_MAX_FILE_SIZE_MB` | Максимальный размер лог-файла до ротации | `10` |
| `LOG_BACKUP_COUNT` | Количество резервных лог-файлов | `5` |
| `API_EXECUTOR_MAX_WORKERS` | Потоков в пуле для веб-запросов | `32` |
| `SCAN_EXECUTOR_MAX_WORKERS` | Потоков в пуле для операций сканирования | `32` |
| `SCAN_HASH_WORKERS` | Потоков для параллельного хеширования | `16` |
| `HASH_CHUNK_SIZE` | Размер блока чтения при хешировании, байт | `1048576` |
| `SCAN_EXTRACT_WORKERS` | **Процессов** для извлечения текста (`ProcessPoolExecutor`) | **`12`** |
| `SLOW_QUERY_THRESHOLD_MS` | Порог медленного SQL-запроса | `1000.0` |
| `EXPLAIN_SLOW_QUERIES` | Включать `EXPLAIN QUERY PLAN` | `True` |
| `EVENT_BUS_QUEUE_SIZE` | Размер очереди шины событий | `1000` |
| `SUBSCRIBER_QUEUE_SIZE` | Размер очереди подписчиков | `100` |
| `INDEX_STATUS_CACHE_TTL_SECONDS` | Время жизни кэша состояния индексации | `300` |
| `INDEX_STATUS_MIN_REFRESH_INTERVAL_SECONDS` | Мин. интервал принудительного пересчёта | `30` |
| `SESSION_CLEANUP_INTERVAL_SECONDS` | Интервал фоновой очистки истёкших сессий | `300` |
| `PASSWORD_MIN_LENGTH` | Минимальная длина пароля | `10` |
| `OPERATION_TIMEOUTS` | Реестр таймаутов блокирующих операций | см. `config.py` |

## Таймауты операций

| Дескриптор | Таймаут, с | Операция |
|---|---|---|
| `scan.extract` | 300 | Извлечение текста одного документа |
| `scan.directory_scan` | 600 | Обход каталога РД |
| `scan.db_write_batch` | 60 | Запись батча документов |
| `scan.cache_load` | 30 | Загрузка кэша `documents` |
| `scan.cancel_grace` | 5 | Ожидание отмены |
| `index.refresh` | 600 | Полный пересчёт индекса |
| `search.query` | 30 | FTS5-запрос |
| `document.page_load` | 30 | Текст страницы |
| `document.delete` | 30 | Удаление документа |
| `render.page` | 30 | PNG-рендер |
| `render.highlights` | 30 | WordIndex |
| `office.preview` | 15 | DOCX/XLSX preview |
| `office.convert` | 180 | LibreOffice → PDF |
| `office.render` | 30 | Office PDF render |
| `auth.login` | 10 | PBKDF2 login |
| `sse.subscription_wait` | 15 | SSE heartbeat wait |

`0` отключает таймаут.

## Проверки

`pytest tests/test_version_consistency.py tests/test_release_clean_install.py`,
`python tools/dds_release.py verify`, `unzip -t`.
