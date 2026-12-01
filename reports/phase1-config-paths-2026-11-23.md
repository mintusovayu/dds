# Этап 1. Контракт config и пути

Дата: 2026-11-23

## 1. Результат

Реализован контракт `config.json`:

- версия контракта;
- валидация структуры;
- preflight путей и прав;
- относительные пути разрешаются от каталога `config.json`,
  а не от текущего рабочего каталога;
- runtime-переопределения производительности;
- CLI-проверка конфигурации;
- единая логика для startup, scan-worker, supervisor и Settings UI.

## 2. Config

Добавлено:

```json
{
  "config_version": 1,
  "dds": {
    "db_path": "dds_base/...",
    "log_directory": "dds_logs",
    "log_level": "INFO"
  },
  "runtime": {
    "scan_extract_workers": 12,
    "scan_hash_workers": 16,
    "scan_executor_max_workers": 32,
    "api_executor_max_workers": 32,
    "max_document_size_mb": 500,
    "max_document_pages": 10000,
    "scan_commit_interval": 500
  }
}
```

Поддерживаемая версия: `1`. Неизвестная версия — ошибка preflight.

## 3. Разрешение путей

Новый модуль:

```text
dds_web/bootstrap/config_contract.py
```

Правило:

```text
config.json в C:\DDS\config.json
dds.db_path = "dds_base/dds.db"
        ↓
C:\DDS\dds_base\dds.db
```

Не зависит от:

- текущего каталога;
- способа запуска;
- рабочего каталога сервиса.

Абсолютные пути сохраняются как есть. `:memory:` не преобразуется.

Разрешаются:

```text
db_path
log_directory
rd_directory
modules_directory
tqr_registry_path
reference_data_path
```

## 4. Preflight

Проверяется:

- `config_version`;
- секция `dds`;
- `db_path` и каталог;
- `log_directory` и право записи;
- `rd_directory` и чтение;
- `modules_directory` — предупреждение;
- TQR/reference data — предупреждение;
- `host`/`port`;
- `runtime` — целые положительные значения;
- свободное место < 100 МБ — предупреждение.

Ошибки блокируют запуск, предупреждения выводятся.

## 5. CLI

```bash
python run.py --validate-config --config config.json
```

Вывод:

```text
ERROR: ...
WARNING: ...
OK: config.json соответствует контракту.
db_path = /abs/path
log_directory = /abs/path
...
```

Код возврата: `0` — валидно, `1` — есть ошибки.

## 6. Интеграция

- `startup.py` — resolve перед созданием компонентов;
- `run.py` — preflight до supervisor/uvicorn;
- `scan_worker.py` — strict preflight;
- `supervisor.py` — resolve для DB/backup/log путей;
- `Settings UI`:
  - `rd_directory` проверяется с учётом config;
  - `db_path` — каталог создаётся/проверяется;
  - `log_directory` — создаётся относительно config;
  - TQR — абсолютная проверка.

`config_path` в runtime-контексте теперь абсолютный.

## 7. Runtime-переопределения

Config `runtime` применяется к `dds_core.domain.config` до создания
runtime-компонентов. Это позволяет менять основные параметры
производительности без правки кода.

Остальные advanced-константы пока остаются в коде; они не входят
в пользовательский контракт этапа 1.

## 8. Тесты

Добавлено 16 тестов:

```text
test_config_contract.py
test_settings_log_directory_relative_to_config
test_resolve_log_file_path_relative_to_config
```

Проверяются:

- относительные пути от config;
- независимость от cwd;
- абсолютные пути и `:memory:`;
- default `dds_base`/`dds_logs`;
- ошибки версии/порта/путей;
- preflight;
- runtime overrides;
- CLI `--validate-config` из другого cwd;
- относительный `log_directory` в Settings API.

Результат:

```text
unit/API .................................. 969 passed, 1 skipped
smoke ..................................... 41 passed
ruff ...................................... passed
mypy ...................................... 193 files, strict
```

## 9. Проверка после монтирования RD

RD смонтирован:

```text
/dev/nvme0n1p5 on /run/media/amin/Shared type ntfs3
/run/media/amin/Shared/РД
```

CLI:

```text
WARNING: Каталог модулей отсутствует: .../dds_modules
OK: config.json соответствует контракту.
db_path = /home/amin/workspace/dds/dds_base/dds_database_restored_20261120_0208.db
rd_directory = /run/media/amin/Shared/РД
reference_data_path = .../docs/default_references.json
tqr_registry_path = .../docs/Реестр TQR ...
log_directory = .../dds_logs
exit=0
```

DDS перезапущен с:

```text
DDS_BUILD_HASH=phase1-config-2026-11-23
```

Проверка запуска **из другого рабочего каталога**:

```text
cwd = /home/amin/workspace
config = /home/amin/workspace/dds/config.json
```

Результат:

```text
/healthz            200 ready
ELAPSED             24,3 с
state               fully_indexed
indexed_files       41 395
duplicates          2 951
search_available    true
DB                  dds_base/...
log                 dds_logs/dds.log
```

Поиск после перезапуска:

```text
"гидро" → 30 документов
```

Следовательно, относительные пути действительно разрешаются
от каталога config, а не от cwd.

## 10. Готовность к этапу 2

Этап 1 закрыт по коду и тестам:

- config-контракт есть;
- все файловые пути не зависят от cwd;
- preflight и CLI есть;
- Settings использует ту же логику;
- тесты покрывают основные сценарии.

Переход к этапу 2 (lifecycle/lock/process tree/autostart)
возможен после:

1. монтирования RD;
2. перезапуска DDS с новым build hash;
3. повторного `--validate-config` на реальном config.
