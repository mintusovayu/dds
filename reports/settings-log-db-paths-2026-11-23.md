# Настройки путей: логи и база данных

Дата: 2026-11-23

## 1. Новые значения по умолчанию

| Настройка | По умолчанию |
|---|---|
| Каталог логов | `dds_logs` |
| Каталог БД | `dds_base` |
| Файл БД (текущий) | `dds_base/dds_database_restored_20261120_0208.db` |
| Backup | `dds_base/backups/` |
| Экспорт имён | `dds_base/dds_file_names.db` |

`config.json`:

```json
{
  "dds": {
    "db_path": "dds_base/dds_database_restored_20261120_0208.db",
    "log_directory": "dds_logs"
  }
}
```

## 2. Что перенесено

Создан каталог:

```text
dds_base/
├── dds_database_restored_20261120_0208.db
├── ... sidecar-файлы
├── dds_file_names.db
└── backups/
    └── dds_backup_20261123_063858.db.xz
```

Создан каталог:

```text
dds_logs/
├── dds.log
├── dds-supervisor-worker.log
├── dds-full-cycle.log
└── dds-full-cycle-restore.log
```

Старые `database/` и корневые `*.log` удалены после переноса.

## 3. Логирование

`dds_web/bootstrap/config_runtime.py`:

```python
resolve_log_file_path(config)
```

Порядок:

1. `DDS_LOG_FILE` — явный override для диагностики/тестов;
2. `dds.log_directory` из `config.json`;
3. `dds_logs/dds.log`.

Supervisor использует:

```text
dds_logs/dds-supervisor-worker.log
```

## 4. UI

В `Настройки → Система` добавлено:

```text
Папка для логов
[dds_logs]
```

Изменение:

- создаёт каталог, если его нет;
- проверяет право записи;
- сохраняет `dds.log_directory` в `config.json`;
- требует перезапуска DDS.

Поле пути к БД остаётся в том же разделе; по умолчанию
используется `dds_base`.

## 5. Конфигурация

Все основные параметры хранятся в `config.json`:

```text
dds.db_path
dds.log_directory
dds.log_level
dds.rd_directory
dds.modules_directory
dds.tqr_registry_path
dds.host / dds.port
auth.*
modules.*
```

`DDS_LOG_FILE` — только операционный override, не обязательная
настройка.

## 6. Проверки

Добавлены тесты:

```text
test_resolve_log_file_path_defaults_to_dds_logs
test_resolve_log_file_path_env_override
test_settings_log_directory_default_and_update
test_system_settings_has_log_directory
test_default_export_directory_prefers_dds_base
```

Результат:

```text
unit/API .................................. 953 passed, 1 skipped
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 192 files, strict
```

## 7. Текущее состояние

```text
http://127.0.0.1:8000/
/healthz → 200 ready
config: db_path=dds_base/..., log_directory=dds_logs
DDS_BUILD_HASH=dds-base-logs-2026-11-23
```

Логи приложения и supervisor пишутся в `dds_logs/`.
База, backup и экспорт имён — в `dds_base/`.
