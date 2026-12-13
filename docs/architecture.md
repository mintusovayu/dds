# Архитектура DDS

## Слои

```text
dds_web → dds_core.application → dds_core.domain
dds_core.infrastructure реализует domain-интерфейсы
dds_core.subprocess_tasks — изолированные worker-функции
```

Запрещено:

- `domain` импортирует application/infrastructure/web;
- `application` импортирует infrastructure/web;
- `infrastructure` импортирует application/web;
- `subprocess_tasks` импортируется кем-либо, кроме composition root.

Проверки: `lint-imports`, `tests/test_architecture_rules.py`,
`tools/check_import_linter_exceptions.py`.

## Компоненты

| Компонент | Ответственность |
|---|---|
| `dds_core/domain` | модели, Protocol-интерфейсы, события, config, нормализация текста |
| `dds_core/application` | сценарии: search, indexer, scan, documents, relations, maintenance |
| `dds_core/infrastructure` | SQLite/FTS5, PyMuPDF, repos, event bus, process runner |
| `dds_web` | FastAPI, routers, schemas, templates/static, bootstrap, supervisor |
| `tools` | release, checks, CLI, target/deploy, research |
| `architecture` | aspects, behavior contracts, exceptions, deprecations |

## Composition root

`dds_web/bootstrap/components.py` собирает `APIContext` и зависимости.
`dds_web/context.py` предоставляет `APIContext`, `CtxDep`, `ScanDeps`.
`dds_web/api.py` — тонкий агрегатор routers без бизнес-логики.

## Интерфейсы и модели

- `IDocumentRepository` — read-side документов.
- `IIndexWriter` — write-side индекса; симметричен read-side.
- `IEventBus` — публикация/подписка, terminal events.
- `IProcessTaskRunner` — process-per-task, forkserver.
- `IDatabase`/`ISqliteConnectionFactory` — SQL и пул соединений.
- `DocumentIndexPlan` — доменный план записи; не зависит от SQLite.
- `DwgSceneArtifact` — контракт сцены DWG.

Правила: интерфейсы не содержат SQL/IO; модели immutable где возможно;
новые поля — через миграции и contract/tests.

## События

`EventBus` публикует доменные события: `Scan*`, `Database*`, `Auth*`,
`AutoLoginPerformed`, `Dwg*`, `OperationTimedOut`, `EventStreamGap`.
SSE транслирует их клиенту. Каждый поток должен завершаться terminal
событием; пустой payload не равен успеху.

## Жизненный цикл

`run.py` → supervisor/worker или прямой запуск → `lifespan`:
конфиг → preflight → recovery при повреждении → миграции → компоненты
→ server. Shutdown закрывает пулы, БД, event bus, background tasks
через `finally`.

Инварианты:

- startup не блокируется отсутствием backup;
- strict layout проверяется до bind;
- shutdown идемпотентен;
- recovery-БД не перезаписывает original.

## Асинхронность и пулы

- `api_executor` — веб-запросы и короткие DB-операции;
- `scan_executor` — сканирование/финализация;
- `preview_executor` — Office/PDF preview;
- `extract_executor` — процессы извлечения текста;
- SSE — отдельные async streams, не занимают API executor.

Блокирующий DB/IO не выполняется в event loop. Таймаут отменяет
awaitable; синхронный thread нельзя прервать средствами Python —
для жёсткой отмены используется process runner.

## Аспекты

Нормативный каталог: `architecture/aspects.yaml` (34 аспекта; включая Rust, Zig-toolchain, target platform, test quality, UI optimization, visual design, aspect interaction и context strategy).
Каждый аспект имеет entrypoints, files, tests, invariants,
dependencies/influences. Поведение критичных аспектов фиксируется в
`architecture/behavior/*.yaml`. Проверки:

```bash
python tools/check_aspects.py --check
python tools/check_behavior.py --check
python tools/agent_context.py --aspect <id>
```

## Границы и унификация

- Один writer на аспект; cross-aspect изменение требует обновления
  `depends_on`/`influences`.
- Новый публичный контракт — через domain/interface + тест.
- Дублирование SQL/моделей/путей не допускается; используйте существующий
  слой или добавляйте интерфейс.
