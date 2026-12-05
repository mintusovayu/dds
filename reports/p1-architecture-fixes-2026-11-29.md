# P1: исправления архитектуры и оптимальности

Дата: 2026-11-29
Статус: P1 закрыт, P2 можно начинать

## 1. P1-1: scan/status без тяжёлого anti-join

`SecondaryScanService.required()` теперь доверяет завершённой
secondary-фазе и не выполняет anti-join по 154k документов.

Логика:

```text
last scan_state = secondary + completed → secondary не требуется
last scan_state = secondary + error/interrupted → проверить pending
last scan_state = primary → проверить pending
```

Локальная проверка:

```text
target (ранее): /api/scan/status 1–7 s
local (после):  6.6 ms
```

Добавлен тест:

```text
test_completed_secondary_skips_pending_anti_join
```

## 2. P1-2: index status не врёт про поиск

При пустом кэше `/api/index/status` всё ещё возвращает `unknown`,
но теперь:

```text
search_available = true, если в documents есть записи
```

Раньше UI показывал «поиск недоступен», хотя поиск работал.
Тяжёлый пересчёт по-прежнему выполняется только по `refresh=true`.

Добавлен тест:

```text
test_cached_unknown_keeps_search_available_when_docs_exist
```

## 3. P1-3: performance gate в CI

Добавлен:

```text
tools/perf_smoke_gate.py
```

Он строит временную БД:

```text
2 000 документов
10 000 FTS5-страниц
```

и проверяет FTS5-поиск:

```text
local: 21 ms
limit: 1500 ms
```

Step добавлен в:

```text
.github/workflows/code-quality.yml
```

Существующий `bench.yml` с порогами WARNING 15% / FAIL 30%
сохранён как основной benchmark-gate.

## 4. P1-4: CSS разделён

```text
base.css        3741 строка   — базовая/desktop-раскладка
responsive.css   787 строк    — mobile/override-слой
```

`responsive.css` подключён после `base.css` с cache-busting:

```html
<link rel="stylesheet" href="/static/css/responsive.css?v={{ build_hash }}">
```

Это уменьшает основной CSS-файл и отделяет responsive-слой.

## 5. Дополнительно исправлено

`/api/system/metrics` ранее отдавал 502: `list_backup_candidates()`
сканировал `*.db` в корне, включая `stage2_db.pre-v20.db` (16 GB).
Теперь в корне — только `dds_backup_*`, в `backups/` — любые
backup-файлы.

```text
before: 502
after:  200, 8.6 ms
```

## 6. Проверка

```text
unit/API .......................... 1079 passed, 2 warnings
smoke/Playwright .................. 58 passed
ruff .............................. passed
mypy .............................. 217 files, strict
vulture (80) ...................... passed
Markdown links .................... 168 files OK
perf gate ......................... 21 ms / 1500 ms
```

## 7. Release

```text
dist/dds-1.1.14.zip
SHA-256: 60ed85ce826e45a6940cfcb5ab07f231ab9ee54da5732ac876227eefc5cff8ff
files: 211
verify: OK
```

Target недоступен; 1.1.14 не развёрнут.

## 8. Остаточные риски

- `/api/index/status` по-прежнему `unknown` до явного refresh;
- target работает на 1.1.6/schema19, deployment не выполнен;
- P2: консолидация legacy/v1 matcher, архивация reports/,
  code splitting bundle.

## 9. Готовность к P2

P1-пункты закрыты, тесты/CI-проверки проходят.
**К P2 готов.**
