# Глубокий аудит DDS — 2026-11-21

Режим: чтение кода и метрик, без изменения production-БД.

## 1. Baseline

```text
Python-файлов:  165
JS-файлов:       18
unit/API:       825 passed
smoke:           20 passed
full:           845 passed
coverage:        82 %
ruff:            passed
ruff format:     passed
mypy:            165 files
lint-imports:    5 kept, 0 broken
docs:            0 errors
```

Положительное:

- `domain` не импортирует верхние слои;
- `application` не импортирует infrastructure и `sqlite3`;
- web не импортирует infrastructure вне `bootstrap`/`lifespan`;
- routers не импортируют infrastructure;
- orphan Python-модулей нет;
- TODO/FIXME/HACK в Python-коде нет;
- мёртвых CSS-селекторов (кроме устаревших комментариев) не найдено;
- управляемые таблицы модулей валидируются, `DROP TABLE` — quoted;
- `scan_pipeline.py` удалён из SQL allowlist.

## 2. Инверсия зависимостей и DI

### 2.1 Что стало лучше

Все API-роутеры и страничные handler-ы используют узкие контракты:

```text
DocumentDeps / SearchDeps / ReferenceDeps / IndexDeps
ModuleDeps / SystemDeps / ScanDeps / PageDeps / AuthActionDeps
```

`APIContext` теперь создаётся только в:

- `dds_web/bootstrap/api_context_factory.py`;
- тестах.

`CtxDep` остался только в `api.py`/`context.py` как совместимый экспорт.

`AuthServiceProtocol` используется в `AuthDep`; `AuthService` и модели
вынесены в `auth_service.py`/`auth_models.py`.

### 2.2 Остающиеся проблемы

1. **`APIContext` — 27 аргументов конструктора.** Роутеры его больше не
   видят, но composition root и тесты всё ещё собирают большой объект.
   Тесты создают его с `None` для тяжёлых зависимостей, что делает
   контракт неявным.
2. **`ApplicationComponents` — 23 конкретных поля infrastructure.**
   Для composition root это нормально, но он остаётся жёстко
   привязанным к SQLite/PyMuPDF-реализациям.
3. **Service locator в middleware/handler-ах:**
   - `auto_login.py` читает `app.state.auth_service`,
     `auto_login_config`, `event_bus`;
   - `http_observability.py` читает `app.state.event_bus`;
   - `auth.get_auth_service` читает `app.state.auth_service`.
   Для FastAPI middleware/exception handler это частично неизбежно,
   но прямые `app.state`-обращения стоит централизовать.
4. **Auth хранит сессии в памяти** и рассчитан на single-worker.
   Ограничение зафиксировано в `deployment.md`, но код не защищает
   от запуска `uvicorn --workers N`.

## 3. Границы application/infrastructure

`DocumentSetExportService` находится в infrastructure, но всё ещё
содержит прикладную политику:

- фильтрацию ролей `official/as/fd`;
- порядок ролей;
- формирование имён каталогов;
- выбор состава для PDF.

В domain вынесен только выбор последней ревизии (`latest_members`).
Следующий шаг — application-service состава комплекта и отдельный
PDF/ZIP writer в infrastructure.

Дополнительно дублируется natural-sort логика:

```text
document_card_query._natural_key
domain/document_set._natural
infrastructure/document_set_export_service._natural
```

Это риск расхождения порядка ревизий между карточкой и экспортом.

## 4. Legacy SQL

Allowlist:

```text
module_loader.py
module_lifecycle.py
reference_data_initializer.py
```

- `module_loader` валидирует `managed_tables` и использует quoted DROP;
- `reference_data_initializer` подставляет только статические имена
  таблиц из внутренней карты;
- `module_loader` по-прежнему исполняет произвольные migration SQL
  и импортирует `entry_point` из manifest — это доверенная граница
  расширений, но её нужно явно документировать.

## 5. Монолиты

```text
scan_orchestrator.py   1027 строк / 59 KB
run_primary_scan        249 строк
scan_pipeline.py       1045 строк / 60 KB
document.js            1944 строки / 110 KB
models.py                58 KB
pages.py                 39 KB
database.py              55 KB
process_task_runner.py   46 KB
```

`auth.py` уменьшен до ~632 строк, `auth_service.py` — 739 строк.
Это улучшение, но сервис всё ещё крупный.

## 6. Broad exceptions

Найдено **96** широких `except Exception/BaseException`.

Ключевые «тихие» места:

- `module_loader.unload_module` — ошибка `module.shutdown()`
  подавляется без лога (строка ~381);
- `bootstrap/background.session_cleanup_loop` — `except: pass`;
- `logging_subscriber` — исключение обработчика подавляется;
- `process_task_runner`/`pymupdf_text_extractor` — часть подавлений
  осознанная (worker/close), но не всегда логируется.

Ранее добавлена диагностика для rollback/DROP, `request_shutdown`
и пропуска PDF; это не покрывает все случаи.

## 7. Покрытие

Общее: **77 %**.

Низкое покрытие:

```text
routers/documents.py        69.2 %
logging_subscriber.py       57.0 %
bootstrap/background.py     36.5 %
routers/system.py           83.4 %
auto_login.py               41.9 %
bootstrap/components.py     45.2 %
module_lifecycle.py         88.3 %
module_loader.py            51.4 %
pages.py                    51.9 %
routers/scan.py             52.9 %
```

Хорошо покрыты:

```text
auth_service.py             98.9 %
domain/document_set.py     100.0 %
scan_pipeline.py            87.6 %
context.py                  88.3 %
```

Главный пробел — `scan_orchestrator` и пользовательские route-ошибки.

## 8. Мёртвый код и чистота

- Python-модулей-сирот нет.
- Реально неиспользуемые публичные имена:
  - `ModuleConfig.get_str/get_bool/get_int` — публичный API модулей;
  - `ScanProgressTracker.get_stuck_processes_count` — диагностика;
  - dunder/`__enter__`/`__exit__` — ложные срабатывания;
  - FastAPI endpoints — используются через декораторы.
- No-op JS API Activity Bar удалён, но в комментариях `app.js` и
  `settings.js` остались упоминания `setSearchIconActive`,
  `getSearchIconActive`, `.doc-render-controls`, Activity Bar.
- В `base.css` остались только комментарии об удалённых `.activity-bar`,
  `.titlebar`, `.doc-render-controls`; реальных правил для них нет.
- **CSS раздут и дублирован:** ~2981 строка / 86 KB, по эвристике
  ~41 группа повторяющихся селекторов (`.doc-header` — 6 раз,
  `.doc-set-panel` — 4, `.doc-meta-inline` — 4, `.doc-title-block` — 3).
  Это следствие последовательных override-блоков; стоит консолидировать.
- JS: 16 файлов, из статики только `node --check`; ESLint и
  JS unit-тестов нет.

## 9. Типизация и качество

```text
mypy:                   164 files
check_untyped_defs:     true
disallow_untyped_defs:  true
ignore_missing_imports: true
noqa/type: ignore:      16
Any в сигнатурах:       12
```

Типизация стала заметно лучше (мало `Any`, auth-протокол), но
`mypy` не является строгим: нетипизированные функции не проверяются
полностью.

## 10. Приоритеты

### P0

1. Зафиксировать/заменить in-memory auth-сессии при multi-worker.
2. Поднять покрытие `scan_orchestrator` (36.7 %) и route-ошибок
   `documents/system/reference`.
3. Убрать `except: pass` в `module_loader.unload_module` и
   `session_cleanup_loop`, добавить диагностику.

### P1

4. Вынести политику состава комплекта из infrastructure в application.
5. Убрать три реализации natural-sort/revision key, оставить одну
   доменную.
6. Разбить `scan_orchestrator`/`scan_pipeline`, затем `document.js`.
7. Консолидировать дублированные CSS-правила и удалить устаревшие
   комментарии.
8. Централизовать `app.state`-доступ в одном helper-модуле.

### P2

9. Включить более строгий mypy (`check_untyped_defs`,
   `disallow_untyped_defs` для новых модулей).
10. Добавить ESLint и JS unit-тесты.
11. Покрыть `logging_subscriber`, `document_metadata_service`,
    `index_status_service`.

## 11. Вывод

Архитектурный каркас устойчив: слои не нарушены, routers больше не
зависят от `APIContext`, SQL в application локализован, module loader
получил защиту имён таблиц, auth разделён на модели/сервис/зависимости.

Основной оставшийся долг — не нарушения слоёв, а:

- крупные модули и дублирование политики;
- in-memory auth при масштабировании;
- низкое покрытие scan/route-ошибок;
- 96 broad exceptions;
- раздутый дублированный CSS и отсутствие JS unit/lint;
- нестрогий mypy.
