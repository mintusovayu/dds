# DDS — Deep Doc Search

## Что это
Полнотекстовый поиск и анализ рабочей документации (РД): индексация PDF (PyMuPDF),
SQLite FTS5, веб-слой FastAPI + Jinja2 + vanilla JS + SSE.
Python >= 3.12 (в текущем venv — 3.14). Flat-layout: пакеты лежат в корне репозитория.

## Запуск и данные
- venv: `.venv` (готов: pytest, pytest-asyncio, ruff, mypy, import-linter, playwright, pre-commit)
- сервер: `python run.py --config config.json` → `http://<host>:<port>` из конфига (сейчас `0.0.0.0:8000`)
- `config.json` в `.gitignore`; шаблон — `config.json.example`
- `rd_directory` = `/run/media/amin/Shared/РД/` — внешний NTFS-раздел, должен быть смонтирован
- `db_path` = `dds_database.db` — **~1.3 ГБ реальных данных**
- логи: `dds.log`

## Команды
Канон — задачи VS Code (`.vscode/tasks.json`); CLI-эквиваленты:

| Что | Команда |
|---|---|
| юнит-тесты | `pytest tests --ignore=tests/smoke --ignore=tests/benchmarks -q` |
| всё (включая smoke и бенчмарки!) | `pytest tests -v` |
| smoke (поднимает run.py на :8765 + Chromium) | `pytest tests/smoke/ -v -ra --strict-markers --tb=short` |
| бенчмарки | `pytest tests/benchmarks/bench_fast.py --benchmark-min-rounds=10 -v` |
| линт / формат | `ruff check .` · `ruff format .` |
| типы | `mypy dds_core dds_web tools` |
| архитектурные контракты | `lint-imports` |
| хуки | `pre-commit run --all-files` |

⚠️ Маркеры `slow`, `smoke`, `benchmark` **объявлены** в `pyproject.toml`, но в тестах
не проставлены. Поэтому `-m "not slow and not smoke"` ничего не исключает —
исключать только путями (`--ignore=tests/smoke --ignore=tests/benchmarks`).

## Архитектура
Зависимости только вниз: `dds_web` → `application` → `domain`; `infrastructure` реализует
доменные интерфейсы.

**Нормативные правила:** [`docs/architecture.md`](docs/architecture.md).
Они обязательны для новых изменений; legacy-исключения перечислены там же.

- `dds_core/domain/` — модели, Protocol-интерфейсы, события, `text_normalization`, `index_plan`
- `dds_core/application/` — сценарии: `search_engine`, `indexer`, `scan_*`,
  `document_relation_builder`, `document_card_query`, `tqr_resolution_service`,
  `document_metadata_service`, `module_*`
- `dds_core/infrastructure/` — SQLite/PyMuPDF: `sqlite_*_repository`, `database`,
  `fts5_search_backend`, `pymupdf_text_extractor`, `process_task_runner`, `event_bus`
- `dds_core/subprocess_tasks/pdf_workers.py` — изолированная worker-функция;
  импорт разрешён только composition root
- `dds_web/api.py` — 43-строчный агрегатор routers
- `dds_web/routers/` — system/modules/search/reference/auth/index/documents/scan
- `dds_web/schemas/` — Pydantic-схемы API
- `dds_web/context.py` — `APIContext`/`CtxDep`/`require_event_bus`
- `dds_web/bootstrap/components.py` — сборка компонентов
- `dds_web/lifespan.py` — startup/shutdown и фоновые задачи
- `dds_web/static/js/*` — vanilla JS, IIFE + `window.DDSApp`

Ключевые инварианты (детали — `docs/architecture.md`):
- `IDocumentRepository` — read-side контракт (ADR-008), симметричный `IIndexWriter`.
- Термины подсветки извлекает сервер (`snippet_builder`); клиент не парсит маркеры FTS5 (ADR-006).
- Cache-busting: `{{ build_hash }}` через `templates.env.globals` (`DDS_BUILD_HASH` → content hash JS/CSS → git short hash → `dev`).
- `AbortController` на вкладку вместо счётчика `_seq` (ADR-007).
- `ProcessTaskRunner`: process-per-task, `forkserver`, `_safe_put` с явным `pickle.dumps` (ADR-004).
- Поиск: FTS5 `unicode61` + BM25, JOIN с `documents`, фильтры через `MetadataFilterQueryBuilder`;
  при `unmatched_only=True` остальные фильтры игнорируются.
- Сканирование: 2 фазы (текст → метаданные + модули), кооперативная отмена через `asyncio.Event`,
  события `Scan*` в статус-бар и SSE.

## ADR и архитектурные проверки
- Журнал: `docs/decisions.md`; новый ADR — строка реестра, номер не переиспользуется.
- `.importlinter` **автогенерируется** из `exceptions.yaml`:
  `python tools/generate_importlinter_config.py`. Руками не править.
- Проверки: `lint-imports`, `tests/test_architecture_rules.py`,
  `tools/check_import_linter_exceptions.py`, `tools/check_no_sql_in_contracts.py`,
  `tools/check_deprecations.py`, `tools/check_module_compatibility.py`,
  `tools/verify_docs_consistency.py`.

## Полный прогон после изменений (normative)

После любого изменения кода, шаблонов, CSS, JS, схем или релизных
артефактов обязательно выполнять полный прогон тестов, а не только
целевой набор:

```sh
.venv/bin/pytest tests -v
```

Если изменение затрагивает frontend/UI, дополнительно:

```sh
.venv/bin/pytest tests/smoke/ -v -ra --strict-markers --tb=short
```

Дополнительно запускать релевантные статические проверки:

```sh
.venv/bin/ruff check <changed files>
.venv/bin/mypy dds_core dds_web tools
lint-imports
```

Итоговый отчёт должен содержать фактические результаты полного
прогона. Нельзя считать изменение готовым, если полный прогон не
выполнен или его результат не приложен.

## Тесты
- `asyncio_mode=auto`, `pythonpath=["."]`, `testpaths=["tests"]`.
- Smoke Chromium хранится вне репозитория: `~/.cache/ms-playwright`.
  Не удаляйте этот кэш при очистке проекта; `.playwright` в репозитории
  не используется.
- smoke: `tests/smoke/conftest.py` поднимает сервер на 8765 и headless Chromium.
- бенчмарки: `bench_fast.py`, `bench_slow.py`, baseline в `baseline.json`.

## DWG text extraction — removed

DWG effective-text subsystem was explicitly deleted on 2026-12-09:
code, API endpoint, `DDS_DWG_TEXT_INDEXING` and `dwg_text_*` tables
(migration v34). Do not reintroduce it without a new ADR.


## DWG viewer surface parity (normative)

У пользователя два разных DWG-просмотрщика:

- полноэкранный `dwg_viewer.js` + `dwg_layers.js`;
- встроенный во вкладку документа `dwg_preview.js` + правая панель
  `document_rail.js`.

Любое пользовательское изменение DWG (порядок отрисовки, текст после
wipeout, белые ACI 7 fill/hatch, порядок слоёв, drag-and-drop, размеры)
обязано быть реализовано и проверено **в обоих** просмотрщиках, если
изменение не явно ограничено только одним. Нельзя считать изменение
готовым, если тест проходит только для полноэкранного `DwgViewer`:
вкладка документа использует `DdsDwgPreview`. При унификации toolbar
все существующие DWG-инструменты должны остаться достижимыми: встроенные
(zoom, fit, layout, серый, overlay, слои) и полноэкранные (select, pan,
ruler, fit, clear, calibrate, reset calibration, plot style, layout, search,
слои, opacity, свойства).

Минимальные smoke-тесты для обеих поверхностей перечислены в
`tests/test_dwg_viewer_surface_contract.py`; этот файл должен оставаться
зелёным. Для архивных Office-файлов действует то же правило LibreOffice
PDF, что и для прямых файлов; native HTML/таблица — только fallback.
Контракты: `architecture/behavior/dwg_viewer.yaml`,
`architecture/behavior/documents_preview.yaml`.

## Native Office preview (normative)

Office PDF, полученный через LibreOffice (включая архивные записи), открывается
во встроенном просмотрщике постранично: одна страница за раз, в общем toolbar
`.doc-nav` с навигацией, масштабом и режимами «По ширине»/«Страница». Wheel
zoom и свободный transform drag-pan обязательны для Office PDF; нативный
scrollbar в viewport не показывается. PDF-специфичные проверки
(`doc-nav-checks`) в native-режиме скрываются; общий toolbar остаётся.
Заголовочное число страниц показывает число страниц выбранного Office-файла,
а при возврате к PDF восстанавливается. Белое поле страницы отделено от тёмного
фона просмотрщика. Тесты: `tests/smoke/test_dwg_viewer.py`,
`tests/test_dwg_viewer_surface_contract.py`; контракты `documents_preview.yaml` ->
`office-pdf-page-controls`, `office-pdf-gestures`.

## Vector PDF viewport (normative)

PDF and LibreOffice-generated Office PDF use the PDF.js viewport
(`dds_web/static/js/pdf_viewport.js`, vendored PDF.js under
`dds_web/static/js/vendor/pdfjs/6.5.438/`). LibreOffice remains the Office
conversion backend on stage 1; WordCraft/GridCraft are stage 2. The viewport
must keep selectable text, highlights, zoom/fit/pan, fullscreen, viewer state,
and a raster/HTML fallback. The old page-image endpoints remain. PDF.js and
its CMaps/fonts/wasm must stay local and license/attribution files must ship.
`DDS_VECTOR_VIEWPORT=0` disables the vector path.

`#tag-card` сворачивается до sticky-заголовка кнопкой с общим
`DdsPanelToggle` (иконка/шеврон/160 ms анимация, как у панели
«Влияющие документы»); `aria-expanded`/`aria-controls` обязательны,
тело дополнительно управляется атрибутом `hidden`. В свёрнутом
состоянии показывается компактная сводка «Источники/Связи/Контекст».
Состояние запоминается по каноническому тегу в localStorage, по
умолчанию карточка раскрыта. Модальная карточка тега не сворачивается.
Release gate `tests/test_release_bundle.py` требует, чтобы изменённые
CSS-файлы были закоммичены (не только JS-бандл).

Office PDF/DOC/XLSX (`native-office-pdf`) использует весь видимый холст
`.doc-native-surface`: viewport без `max-width:1100px` и фиксированной
высоты, `overflow:hidden`, fit-width от фактической ширины viewport.
Свободный pan обрезается только по реальному краю холста. Контракты:
`documents_preview.yaml` -> `office-pdf-canvas-boundary`,
`ui_optimization.yaml` -> `tag-card-collapsible`,
`ui_experience.yaml` -> `panel-build-pattern`.

## Viewer toolbar geometry (normative)

PDF, встроенный DWG и Office PDF используют одну рамку панели
`.doc-nav-controls`: навигация по страницам/листу слева, zoom-группа
прижата вправо, дополнительные функции вьювера (`doc-nav-checks` у PDF,
`.doc-viewer-tools` у DWG) находятся внутри рамки и правее zoom. Для
DOC/XLSX действует та же геометрия. Дублирующиеся toolbar CSS-блоки
запрещены. Контракт: `architecture/behavior/ui_optimization.yaml` ->
`viewer-toolbar-geometry`, `architecture/behavior/ui_experience.yaml` ->
`viewer-toolbar-host`.

## Viewer state (normative)

PDF, встроенный DWG и Office PDF используют общий `DdsViewerState`
(`dds_web/static/js/viewer_state.js`). Состояние живёт в памяти вкладки и
ключается по документу, режиму и выбранному Office-контенту.

- переключение режимов сохраняет точные zoom, fit-mode, pan (и layout/page);
- смена страницы/листа сохраняет fit/zoom и сбрасывает pan;
- смена выбранного Office-файла/записи архива сбрасывает в fit-width;
- первое открытие PDF/Office — fit-width, DWG — fit;
- fullscreen и возврат из него состояние не меняют;
- явные fit/reset действия обновляют состояние, старые async-рендеры не
  должны применять устаревший pan.

Панель DWG `Серый`/`Совмещение` — icon-only, с `title`, `aria-label` и
`aria-pressed`; подписи в shared toolbar не дублируются. Встроенный старый
toolbar/footer после переноса в `.doc-nav` удалён, как мёртвый код.
Контракты: `architecture/behavior/ui_optimization.yaml`,
`documents_preview.yaml`, `dwg_viewer.yaml`.

## DWG 3D backend: сохранить на будущее

3D-бэкенд DWG **не удалять и не отключать**. Это зарезервированная
функциональность на будущее, даже если в UI вкладка 3D временно скрыта.

Не удалять и не переименовывать без отдельного прямого решения:

- HTTP endpoint `GET /api/documents/{id}/dwg/mesh`;
- Rust mesh-код и сборку mesh;
- subprocess/контейнерные обвязки mesh;
- тесты и fixtures, относящиеся к mesh;
- поля/форматы mesh-артефактов.

Удаление 3D-вкладки из текущего интерфейса не является основанием
удалять backend. Изменения UI не должны ломать mesh API.

## Target deploy после изменений (normative)

После зелёного полного прогона тестов для каждого релиза обязательно
формировать deploy-скрипт и минимальный архив на таргет:

1. Собрать release:
   ```sh
   python tools/dds_release.py build --root . --output dist
   python tools/dds_release.py verify dist/dds-<version>.zip
   ```
2. Обновить `tools/target_prepare_windows.ps1`:
   - `ExpectedSidecarSha256`;
   - `ExpectedReleaseSha256`;
   - версию в примерах/документации.
3. Сформировать минимальный target archive:
   ```text
   dist/dds-<version>-target-deploy.zip
   ```
   Внутри: `DEPLOY.md`, `SIDECAR-NOTE.md`, `RELEASE-SHA256.txt`,
   release zip и `target_prepare_windows.ps1`.
4. Проверить архив:
   ```sh
   unzip -t dist/dds-<version>-target-deploy.zip
   ```
5. Выполнить target deploy/readiness/smoke по `target_prepare_windows.ps1`
   или приложить причину, почему target недоступен.

Без deploy-скрипта и проверенного минимального target archive релиз
не считается переданным.

## Stateful icon controls

Любая **icon-only** кнопка, которая переводит интерфейс в устойчивое
состояние (fullscreen, видимость/изоляция слоя, раскрытие аккордеона,
тема, плотность и т.п.), обязана менять глиф между состояниями.

Требуется:

- два визуально различимых состояния иконки;
- `aria-pressed` или `aria-expanded` с актуальным значением;
- `title`/`aria-label`, описывающий действие;
- состояние должно обновляться и при программном выходе
  (Escape, закрытие вкладки, смена режима).

Статичная иконка у stateful-контрола считается дефектом.

## Бэкап и эксперименты
Перед изменением схемы, миграцией или массовой записью — снимок БД на внешний диск:
`sqlite3 dds_database.db ".backup '/run/media/amin/Shared/dds_backup_$(date +%F_%H%M).db'"`
Свободное место проверять: `df -h /run/media/amin/Shared` (~69 ГБ).
Эксперименты со сканированием — только на отдельной БД и тестовом каталоге, не на боевой.

## Осторожно
- `dds_database.db*` (~1.3 ГБ реальных данных): только чтение; схему менять через миграции и
  `schema_version`, а не вручную.
- Полное сканирование РД — тяжёлая операция (внешний NTFS); не запускать без явной просьбы.
- Не трогать: `dds.log`, `__pycache__/`, `.venv/`, `config.json` (секреты в `auth`).
- `docs/decisions.md` — журнал решений, а не заметки: правки осознанно.

## Build/test toolchains are persistent

DDS cross-builds the Windows DWG sidecar **on this workstation**.

- Keep the Rust toolchain, `x86_64-pc-windows-gnu` std, Zig, w64devkit
  mingw libraries, Cargo registry and build cache:
  `.rustup/`, `.cargo-home/`, `.cargo-target/`, `.toolchains/`,
  `.zig-cache/`.
- Build with `./tools/dwg_extract/build-windows.sh`.
- Never delete these directories or the Playwright browser cache
  (`~/.cache/ms-playwright`) during cleanup. They are required for
  cross-compilation and smoke tests, even though they are git-ignored.
- The only exception is an explicit user request to remove a toolchain.

## Windows DWG sidecar build parameters (normative)

These settings are part of the project rule. The Windows sidecar is
cross-built **on this workstation**; do not replace it with a build from
another machine unless explicitly requested.

```text
Target triple:       x86_64-pc-windows-gnu
Rust toolchain:      stable 1.97.1, target std installed in `.rustup/`
Zig:                 0.15.2  (`.toolchains/zig-x86_64-linux-0.15.2`)
MinGW import libs:   w64devkit 2.12 / GCC 16.2
                     (`.toolchains/w64devkit/w64devkit/lib`)
Cargo:               `.cargo-home/`, `Cargo.lock`, `--locked`
Build cache:         `.cargo-target/`
Zig cache:           `.zig-cache/`
Linker:              `.toolchains/zigcc-windows.sh`
dlltool/ar wrappers: `.toolchains/bin/x86_64-w64-mingw32-*`
```

Release profile in `tools/dwg_extract/Cargo.toml`:

```toml
[profile.release]
opt-level = 3
lto = "thin"
codegen-units = 1
strip = "symbols"
# panic remains "unwind": parsing errors must not abort the process
```

Required environment (the build script sets all of it):

```sh
RUSTUP_HOME="$ROOT/.rustup"
CARGO_HOME="$ROOT/.cargo-home"
CARGO_TARGET_DIR="$ROOT/.cargo-target"
PATH="$ROOT/.toolchains/bin:$PATH"
CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER="$ROOT/.toolchains/zigcc-windows.sh"
ZIG_GLOBAL_CACHE_DIR="$ROOT/.zig-cache"
ZIG_LOCAL_CACHE_DIR="$ROOT/.zig-cache"
```

Build and install:

```sh
./tools/dwg_extract/build-windows.sh
```

The script must run exactly:

```sh
cargo build --locked \
  --manifest-path tools/dwg_extract/Cargo.toml \
  --release --target x86_64-pc-windows-gnu
```

then copy the result to `tools/dwg_extract/bin/dds-dwg-extract.exe` and
print its SHA-256.

Check after every rebuild:

```sh
file tools/dwg_extract/bin/dds-dwg-extract.exe
objdump -p tools/dwg_extract/bin/dds-dwg-extract.exe | \
  grep -E 'DllCharacteristics|DLL Name'
sha256sum tools/dwg_extract/bin/dds-dwg-extract.exe
```

Requirements:
- PE32+ x86-64 console, no `.debug_*`/symbol table;
- `HIGH_ENTROPY_VA`, `DYNAMIC_BASE`, `NX_COMPAT` present;
- Windows 10+ compatibility;
- sidecar SHA in `tools/target_prepare_windows.ps1` updated after rebuild.

Never delete `.rustup/`, `.cargo-home/`, `.cargo-target/`, `.toolchains/`,
`.zig-cache/`, or `~/.cache/ms-playwright`. Changes to these parameters
require updating this rule and `docs/documents-and-dwg.md` in the same
change.

## Versioning and release artifacts (normative)

Every delivery change must be tied to a new program version. Do not build
or hand over a release archive whose version is unchanged.

1. Increment the version according to SemVer:
   - **patch** — fixes, UI/CSS/text changes, tests and docs included in the
     release;
   - **minor** — new user-visible capability;
   - **major** — breaking API/data/contract change.
2. Update both files in the same change:
   - `dds_core/domain/config.py` → `APP_VERSION`;
   - `pyproject.toml` → `[project].version`.
3. Run the consistency test:
   ```sh
   pytest tests/test_version_consistency.py -q
   ```
4. Build the release with the **same** version:
   ```sh
   python tools/dds_release.py build --root . --output dist
   # CLI defaults to APP_VERSION; --version must match it
   ```
5. Verify the archive and update `tools/target_prepare_windows.ps1`
   expected hashes:
   ```sh
   python tools/dds_release.py verify dist/dds-<version>.zip
   ```
6. Build the target bundle with the versioned name:
   ```text
   dist/dds-<version>-target-deploy.zip
   ```
   Inside it, `DEPLOY.md`, `SIDECAR-NOTE.md`, `RELEASE-SHA256.txt` and the
   `-ReleaseZip` example must use the same version.

A version bump is required for changes to runtime code, API/schemas,
frontend bundles, DWG sidecar, deploy scripts, or documentation shipped
inside the release. Do not reuse a previous archive name.

## Aspect Agent Protocol (normative)

Перед изменением кода:

1. выберите аспект из `architecture/aspects.yaml`;
2. получите ограниченный контекст:
   `python tools/agent_context.py --aspect <id>`;
3. прочитайте `architecture/behavior/<id>.yaml`;
4. проверьте границы:
   `python tools/check_aspects.py --aspect <id>` и
   `python tools/check_behavior.py --aspect <id>`.

Правила:

- один writer на аспект; параллельно — только чтение/ревью;
- behavior contract обновляется в том же изменении, что и код;
- нельзя выходить за файлы slice без обновления `depends_on`/`influences`;
- завершение без фактического вывода `check_aspects --check`,
  `check_behavior --check`, полного pytest и статических проверок
  недопустимо;
- для maintenance/startup/scan locks используйте TLA+ или явную
  transition-модель, а не только текстовое описание.

Подробно: `docs/development.md`.
