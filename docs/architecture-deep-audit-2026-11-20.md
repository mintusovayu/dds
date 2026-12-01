# Глубокий аудит архитектуры и качества DDS

Дата: 2026-11-20
Режим: только чтение, без изменения production-БД.

## 1. Baseline

```text
Python-файлов:       164 (dds_core + dds_web + tools)
JS-файлов:            16
unit/API:             825 passed
smoke:                20 passed
full:                 845 passed
coverage:             77 %
ruff:                 passed
mypy:                 164 files, passed
lint-imports:         5 kept, 0 broken
docs consistency:     0 errors
```

## 2. Сильные стороны

- Направление зависимостей соблюдается: `domain → application`,
  `infrastructure → domain`, `web → application`; `lint-imports`
  проходит без нарушений.
- `application` не импортирует `sqlite3`/infrastructure; проверка
  есть в `test_architecture_rules.py`.
- Routers не импортируют infrastructure; composition root
  сосредоточен в `dds_web/lifespan.py` и `dds_web/bootstrap/`.
- Нет orphan Python-модулей и неиспользуемых импортов по ruff.
- `mypy` и `ruff` проходят, документация согласована.
- Хорошо выделены доменные модели, event bus, FTS5-адаптер,
  word-index/coordinate diagnostics, repository-протоколы.

## 3. Ключевые находки

| Приоритет | Область | Находка |
|---|---|---|
| P0 | `module_loader.py` | `managed_tables` из manifest подставляются в `DROP TABLE IF EXISTS {table_name}` без валидации; внешний manifest может сломать/изменить схему |
| P0 | module subsystem | Нет тестов на `DependencyChecker`, `ModuleLoader`, `ModuleLifecycle`; покрытие 12/16/17 % |
| P0 | auth | `AuthService` хранит пользователей и сессии в памяти процесса и явно рассчитан на single-worker; при нескольких workers сессии не разделяются |
| P1 | DI | `APIContext` — 27 аргументов конструктора; routes получают весь контейнер вместо узких зависимостей |
| P1 | DI/auth | `get_auth_service`, auto-login и observability читают `request.app.state.*`; нет `IAuthService`-протокола и constructor injection |
| P1 | boundaries | `DocumentSetExportService` в infrastructure содержит бизнес-политику: latest revision, исключение TQR, роли AS/FD; дублирует группировку `DocumentCardQuery` |
| P1 | monoliths | `scan_orchestrator.run_primary_scan` — 321 строка; `scan_pipeline` — 59 KB; `document.js` — 114 KB; `auth.py` — 69 KB |
| P1 | tests | `ScanOrchestrator` — 37 %, `DocumentMetadataService` — 34 %, `IndexStatusService` — 36 %, `documents` router — 32 % |
| P2 | dead code | Мёртвые CSS-классы после удаления Activity Bar и старых карточек; no-op API иконки поиска |
| P2 | exceptions | 95 broad `except Exception`; есть `except Exception: pass` с потерей диагностики |
| P2 | SQL allowlist | `scan_pipeline.py` остаётся в legacy allowlist, хотя SQL в нём больше нет |
| P2 | frontend quality | Нет ESLint/JS unit-тестов; только smoke; огромные модули |
| P2 | debug route | `/api/debug/filter-events` не требует авторизации и пишет произвольные данные в stdout |

## 4. DI и архитектура

### 4.1 APIContext

`APIContext` принимает 27 аргументов. Это удобно для FastAPI, но:

- routes зависят от всего контейнера;
- сложно тестировать и подменять зависимости;
- легко добавить связанность между независимыми функциями.

Рекомендация: разбить на узкие фасады/Protocol-зависимости:
`SearchDeps`, `DocumentDeps`, `ScanDeps`, `AdminDeps`, `ExportDeps`.
`CtxDep` оставить только в composition root или использовать
`Depends` на конкретный сервис.

### 4.2 Auth

`AuthService` — корректный по паролям, но:

- хранит пользователей и сессии в памяти;
- рассчитан на один uvicorn worker;
- `get_auth_service` читает `request.app.state`, а не получает
  сервис через конструктор/Protocol;
- `auto_login` и `http_observability` также обращаются к
  `app.state` напрямую.

Если production остаётся single-worker — это допустимо, но должно
быть явно зафиксировано в deployment-документе. При масштабировании
нужен persistent/shared session store (SQLite/Redis) и `IAuthService`.

### 4.3 Application/Infrastructure

`DocumentSetExportService` находится в infrastructure, но принимает
решения:

- какая ревизия последняя;
- какие роли включать;
- что исключать (TQR);
- как группировать документы.

Это application-политика. Инфраструктуре следует оставить только
PDF/ZIP writer, а выбор состава комплекта вынести в application
resolver. Сейчас логика дублируется с `DocumentCardQuery`.

### 4.4 Legacy SQL

SQL в application разрешён только allowlist-ом:

```text
module_loader.py
module_lifecycle.py
reference_data_initializer.py
scan_pipeline.py
```

`scan_pipeline.py` больше не содержит SQL, но остаётся в allowlist —
правило устарело. В `module_loader.py` есть f-string DDL/DROP.

Нужно:

- валидировать имена таблиц (`^[A-Za-z_][A-Za-z0-9_]*$`);
- проверять таблицы по allowlist/реестру модуля;
- убрать `scan_pipeline.py` из allowlist;
- добавить тест, запрещающий f-string DDL без валидации.

## 5. Мёртвый код и CSS

Подтверждённые кандидаты после последних UI-изменений:

```text
.activity-bar, .activity-bar__*
.doc-render-controls
.doc-card__header
.doc-card__badge*
.doc-card__file-actions
.doc-card__code
.doc-file-meta__facts
.doc-card__set-revisions
.page-render-fallback
```

`setSearchIconActive` / `getSearchIconActive` в `app.js` больше не
управляют существующей иконкой: Activity Bar удалён. `settings.js`
всё ещё вызывает эти no-op методы. API и вызовы следует удалить.

`ModuleConfig.get_str/get_bool/get_int` и
`ScanProgressTracker.get_stuck_processes_count` — осознанно
публичные/diagnostic API, не удалять.

Python-модулей-сирот нет; F401/F841 чистые.

## 6. Покрытие и тестовые пробелы

Низкое покрытие:

```text
dependency_checker.py       12 %
module_loader.py            16 %
module_lifecycle.py         17 %
document_metadata_service.py 34 %
index_status_service.py     36 %
scan_orchestrator.py        37 %
logging_subscriber.py       34 %
auto_login.py               42 %
routers/documents.py        32 %
routers/system.py           39 %
bootstrap/components.py     45 %
pages.py                    53 %
```

Приоритетные пробелы:

- module lifecycle/dependency checker (критично для расширений);
- scan orchestration: ошибки, отмена, background/secondary;
- metadata/index status services;
- routers: ошибки, права, граничные payload;
- JS: нет unit/lint, только smoke.

Текущий `pytest tests` собирает 742 теста; smoke 20; coverage 75 %.

## 7. Broad exceptions

95 широких обработчиков. Опасные места:

- `module_loader._rollback_module` — `except Exception: pass` вокруг
  DROP TABLE;
- `module_lifecycle` shutdown suppression;
- `document_set_export_service` пропускает повреждённый PDF без
  сообщения пользователю;
- scan paths превращают ошибки в счётчики, не всегда сохраняя
  причину.

Рекомендация: оставить broad только на границах (HTTP/worker),
логировать `exception_info`, использовать конкретные доменные
исключения; для rollback — отдельный журнал.

## 8. Frontend

- 15 JS-файлов, самый большой `document.js` 114 KB.
- Нет ESLint/prettier/JS unit-тестов; `node --check` вручную.
- Дублируется SSE-обработка сканирования в `scan_monitor.js`
  и `settings.js`.
- `base.css` 86 KB; часть классов мертва.
- Следует ввести ESLint (no-unused-vars, no-undef), unit-тесты
  на чистые функции (`DocumentUtils`, `_revisionBadges`,
  `_documentCode`, tree rendering) и удалить dead CSS.

## 9. Приоритетный план

### P0

1. Валидация `managed_tables` и DDL в module loader.
2. Тесты `DependencyChecker`/`ModuleLoader`/`ModuleLifecycle`.
3. Зафиксировать single-worker auth или вынести сессии в БД.
4. Убрать `scan_pipeline.py` из legacy SQL allowlist.

### P1

5. Разбить `APIContext` на узкие зависимости; ввести `IAuthService`.
6. Вынести политику состава комплекта из infrastructure в application;
   переиспользовать её в card query и export service.
7. Разбить `scan_orchestrator`, `scan_pipeline`, `auth.py`,
   `document.js` на модули.
8. Поднять покрытие orchestrator/module/metadata до 60–70 %.

### P2

9. Удалить dead CSS и no-op search-icon API.
10. Сократить broad exceptions и добавить диагностические логи.
11. Добавить ESLint и JS unit-тесты.
12. Удалить/закрыть debug-route `filter-events`.

## 10. Вывод

Архитектурный каркас DDS в целом правильный: слои разделены,
Protocols используются, composition root локализован, статические
проверки чистые. Основной долг — не нарушения слоёв, а:

- непроверенная module subsystem;
- слишком широкий `APIContext`/service-locator-паттерны;
- монолитные файлы;
- business-политика в infrastructure;
- низкое покрытие критических сценариев;
- накопившийся мёртвый CSS/no-op JS.

Наиболее опасная конкретная точка — динамический `DROP TABLE`
по данным manifest без валидации идентификаторов.
