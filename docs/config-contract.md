# Конфигурация DDS: контракт и пути

## Версия

Актуальная версия:

```json
"config_version": 1
```

Неизвестная версия блокирует запуск.

## Основные секции

```json
{
  "config_version": 1,
  "dds": {
    "db_path": "dds_base/dds_database.db",
    "log_directory": "dds_logs",
    "log_level": "INFO",
    "rd_directory": "/path/to/rd",
    "modules_directory": "dds_modules",
    "tqr_registry_path": "docs/registry.xlsx",
    "reference_data_path": "docs/default_references.json",
    "host": "0.0.0.0",
    "port": 8000,
    "backup_keep": 30
  },
  "runtime": {
    "scan_extract_workers": "auto",
    "scan_hash_workers": "auto",
    "scan_executor_max_workers": "auto",
    "api_executor_max_workers": "auto",
    "max_document_size_mb": 500,
    "max_document_pages": 10000,
    "scan_commit_interval": 500
  },
  "security": {
    "headers_enabled": true,
    "trusted_proxies": [],
    "login_max_attempts": 0,
    "login_window_seconds": 900,
    "hsts_seconds": 31536000
  },
  "modules": {},
  "auth": {}
}
```

## Пути

Относительные пути разрешаются **от каталога `config.json`**, а не
от текущего рабочего каталога:

```text
C:\DDS\config.json
dds.db_path = "dds_base/dds.db"
→ C:\DDS\dds_base\dds.db
```

Абсолютные пути используются без изменений.
`:memory:` не преобразуется.

Разрешаются:

```text
db_path
log_directory
rd_directory
modules_directory
tqr_registry_path
reference_data_path
```

## Runtime

Параметры `runtime` применяются к core-конфигурации до создания
runtime-компонентов. Значение `"auto"` для worker'ов выбирается
по числу CPU с ограничением текущего cap. Неизвестные ключи дают
предупреждение.

## Проверка

```bash
python run.py --validate-config --config config.json
```

Возвращает:

- `0` — конфигурация валидна;
- `1` — есть ошибки.

Проверяются:

- версия контракта;
- обязательные пути;
- права на запись БД/логов;
- доступность RD;
- `host`/`port`;
- runtime-значения;
- свободное место (предупреждение).

## Preflight при запуске

`run.py` выполняет preflight до supervisor/uvicorn.
`scan-worker` выполняет ту же проверку перед стартом.

Если RD не смонтирован, запуск блокируется с понятной ошибкой —
это ожидаемое поведение, а не аварийный traceback.
