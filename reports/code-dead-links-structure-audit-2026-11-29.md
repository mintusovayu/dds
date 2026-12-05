# Аудит мёртвого кода, ссылок и структуры

Дата: 2026-11-29
Статус: проверка выполнена; безопасные правки внесены

## 1. Методика

Проверено:

- `ruff check dds_core dds_web tests tools run.py`;
- `mypy dds_core dds_web tools run.py --strict`;
- `lint-imports` (архитектурные контракты);
- полный unit/API и smoke-прогон;
- анализ AST/import-графа;
- поиск TODO/FIXME/legacy/deprecated/atavism-маркеров;
- проверка Markdown-ссылок;
- проверка статических `src`/`href` ссылок;
- `tools/verify_docs_consistency.py`;
- `git diff --check`;
- обзор top-level структуры и сгенерированных артефактов.

## 2. Итог проверки

```text
ruff .............................. passed
mypy .............................. 216 files, strict
unit/API .......................... 1079 passed, 2 warnings
smoke/Playwright .................. 58 passed
lint-imports ...................... 5 kept, 0 broken
docs consistency .................. 0 errors
```

Неиспользуемых импортов/переменных, которые ловит `ruff`, нет.
Архитектурные контракты не нарушены.

## 3. Мёртвый/подозрительный код

### 3.1. `DwgPdfAuditService` — orphan

```text
dds_core/application/dwg_pdf_audit_service.py
```

Импортируется только тестом:

```text
tests/test_dwg_pdf_audit_service.py
```

В `bootstrap/components.py` не подключается. Production audit-карта
строится внутри `NativeFileService` (Stage 4).

Это **кандидат на удаление или перенос в tools**. Автоматически не
удалён: файл и тест являются частью Stage 3 evidence.

### 3.2. Legacy-парсер

```text
dds_core/application/file_name_parser.py::parse_file_name
```

Используется только тестами; production использует
`parse_document_name`. Это осознанный legacy-контракт, не удалять
без проверки внешних модулей.

### 3.3. `set_key_from_family`

```text
dds_core/domain/document_set.py::set_key_from_family
```

Используется только тестом; production-код вычисляет ключ комплекта
в другом месте. Кандидат на удаление после подтверждения, что
внешние модули его не используют.

### 3.4. Остальное

- `native_file_matcher.py` — не мёртвый: используется в legacy/shadow.
- `dwg_pdf_matching.py` — не мёртвый: используется v1.
- `dds-main.bundle.js` — сгенерированный артефакт, не редактировать
  вручную; проверяется `build_frontend_bundle.py --check`.
- Исторические отчёты в `reports/` — evidence, не runtime-код.

## 4. Ссылки

Найдено и исправлено 6 битых Markdown-ссылок:

- `docs/architecture-remediation-2026-11-20.md` → путь к
  `dds_core/domain/document_set.py`;
- `docs/file-name-patterns-2026-11-18.md` → 4 отсутствующих
  CSV/JSON-артефакта и путь к `tools/analyze_tqr.py`.

Отсутствующие исторические CSV/JSON заменены на code-ссылки с
пометкой «файл отсутствует», чтобы не создавать ложные ссылки.

После исправления:

```text
Markdown links: 46, broken: 0
Static src/href: 29, broken: 0
```

Единственное `/static/js/*.js` — текст комментария, не реальный тег.

## 5. Структура и сгенерированные файлы

Удалены только временные артефакты:

```text
.tooling-winrm/       — временный WinRM-клиент
target-logs/          — скачанные target-логи
.mypy_cache/          — кэш
.pytest_cache/        — кэш
.ruff_cache/          — кэш
__pycache__/          — кэш
```

Намеренно сохранены:

```text
dds_base/                 — старые БД, на которые указывает config.json
stage2_db.db              — рабочая копия target
stage2_db.pre-v20.db      — rollback-снимок
dist/                     — release-пакеты
dds_logs/                 — рабочие логи
reports/                  — evidence
mobile-ui-rd/             — RD-каталог текущего запуска
```

Не удалялись исторические БД и release-архивы: они нужны для
rollback/сверки.

## 6. Мелкие atavism-находки

- `git diff --check` показывает trailing whitespace в старом блоке
  `dds_web/static/css/base.css`; косметика, массово не правилась.
- Комментарий в `dds_core/domain/config.py` про «Stage 4 переключит
  feature flag» обновлён: v1 уже реализован.
- `docs/architecture.md` дополнен полями `doc_title` и
  `building_object_code`, индексом `idx_documents_building_object_code`
  и уточнением, что `object_code` — WBS.

## 7. Рекомендации

1. Решить судьбу `DwgPdfAuditService`: удалить или перенести в tools.
2. Добавить `vulture`/аналог в CI для поиска неиспользуемых символов.
3. Добавить Markdown link-check в CI.
4. Не редактировать `dds-main.bundle.js` вручную — только через
   `tools/build_frontend_bundle.py`.

## 8. Статус

Критических мёртвых участков, влияющих на runtime, не обнаружено.
Найдены два orphan/legacy-кандидата, битые ссылки исправлены,
структура и сгенерированные артефакты проверены.

Коммит не создавался.
