# Архитектура запуска DDS: быстрый неинтерактивный старт

Дата: 2026-11-22

## 1. Проблема

Текущий `run.py` перед созданием uvicorn выполнял `_preflight_database`,
и при необходимости миграции вызывал:

```python
input("Обновить базу данных до актуальной версии? [y/N]: ")
```

Это создавало два отказа:

1. Автоматический/удалённый запуск зависал в ожидании ввода.
2. Администратор не видел признаков активности во время миграции.

Сервер не начинал слушать порт до завершения миграции, поэтому
`192.168.0.151:8000` не отвечал, пока кто-то не нажмёт `y`.

## 2. Новая модель запуска

### Режимы миграции

```text
DDS_DB_MIGRATION_MODE=auto   # по умолчанию: без prompt, мигрировать
DDS_DB_MIGRATION_MODE=ask    # интерактивный режим для оператора
DDS_DB_MIGRATION_MODE=never  # не мигрировать, уйти в recovery
```

CLI:

```bash
python run.py --config config.json
python run.py --config config.json --migration-mode ask
python run.py --config config.json --yes
```

Приоритет:

```text
--yes > --migration-mode > DDS_DB_MIGRATION_MODE > auto
```

По умолчанию `input()` **не вызывается**.

### Порядок

```text
1. Чтение config.json
2. Быстрая проверка схемы БД
3. Если нужна миграция:
   - печать этапа и времени;
   - heartbeat каждые 5 секунд;
   - progress callback по миграциям;
   - миграция без prompt;
4. Создание FastAPI/lifespan
5. Инициализация компонентов
6. uvicorn bind/listen
```

Проверка БД и миграция остаются до bind: приложение не должно
принимать запросы на несовместимой схеме.

## 3. StartupReporter

Добавлен класс в `run.py`:

```python
class StartupReporter:
    def stage(name, detail=""): ...
    def start_heartbeat(interval=5.0): ...
    def stop_heartbeat(): ...
```

Вывод:

```text
[    0.0s] config: config.json
[    0.1s] database: проверка схемы
[    0.2s] database: применение миграции
[    5.2s] ... выполняется: migration
[    5.3s] migration: миграция схемы до v16
[    5.4s] application: создание FastAPI/lifespan
[    5.5s] server: http://0.0.0.0:8000
```

Heartbeat показывает, что процесс жив, даже если одна миграция
выполняется долго.

## 4. Прогресс миграции

`DatabaseManager.migrate(progress=callback)` теперь принимает callback:

```python
manager.migrate(progress=lambda version, detail: report.stage(
    "migration", f"{detail} (v{version})"
))
```

Callback вызывается перед каждой миграцией. Для v16 дополнительно
выполняется backfill `text_index_page_map` из `text_index_fts`.

## 5. Что осталось для «мгновенного» HTTP

Сейчас порт открывается после миграции. Это осознанно: приложение
не должно принимать поисковые запросы на несовместимой схеме.

Следующий возможный шаг — **bootstrap-сервер**:

```text
порт :8000
  /health  → 503 + stage="migration", elapsed, ETA
  /        → простая страница «DDS запускается»
  после миграции → передать порт основному uvicorn
```

Это требует отдельного socket-handoff/ASGI bootstrap и не входит
в текущий инкремент. Сейчас вместо этого:

- нет prompt;
- есть stage/heartbeat;
- сервер запускается сразу после миграции.

## 6. Тесты

Добавлены:

- `test_reporter_prints_stages`;
- `test_migration_progress_callback`;
- `test_preflight_auto_does_not_read_stdin`;
- проверка `migrate(progress=...)` в миграционных тестах.

Результат:

```text
pytest tests --ignore=tests/benchmarks .... 960 passed
smoke ..................................... 31 passed
unit/API .................................. 929 passed
ruff ...................................... passed
mypy ...................................... 190 files, strict
import-linter ............................. 5/5 kept
docs ...................................... 0 errors
```

## 7. Эксплуатация

На целевой машине:

```bash
# безопасный первый запуск: backup БД вручную, затем
python run.py --config config.json --migration-mode auto

# если нужно вручную подтвердить миграцию
python run.py --config config.json --migration-mode ask

# запретить миграцию (recovery)
python run.py --config config.json --migration-mode never
```

Перед auto-миграцией всё равно рекомендуется сделать backup:
автоматический backup в этот инкремент не включён.
