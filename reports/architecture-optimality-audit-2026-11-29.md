# Архитектура, структура и оптимальность DDS

Дата: 2026-11-29
Статус: аудит выполнен; критический дефект `/api/system/metrics` исправлен

## 1. Вердикт

Архитектура слоёв в порядке:

```text
domain ← application ← infrastructure ← dds_web
```

```text
lint-imports ...................... 5 kept, 0 broken
architecture rules ................ 6 passed
SQL в контрактах .................. 0
deprecations ...................... OK
```

Критических архитектурных нарушений нет. Основные проблемы —
оптимизация тяжёлых read-side запросов, монолитный frontend,
технический долг двух matcher-путей и ручной deployment target.

## 2. Найденный и исправленный дефект

### `/api/system/metrics` → 502

Причина: `list_backup_candidates()` искал `*.db` **в корне БД**.
В корне лежала `stage2_db.pre-v20.db` (16 GB), и `quick_check`
по ней блокировал `/api/system/metrics` до supervisor-таймаута.

Исправление:

- в корне БД кандидаты — только `dds_backup_*`;
- в каталоге `backups/` — любые backup-файлы, включая legacy `good.db`;
- добавлен тест, что `stage2_db.pre-v20.db` не считается backup.

Результат на локальной копии:

```text
до:  /api/system/metrics → 502
после: 200, 8.2 ms
```

## 3. Измерения

Локальная копия target, schema20, 154 060 документов:

```text
/api/readyz         5.3 ms
/api/scan/status    4–13 ms
/api/index/status   3–5 ms
/api/search «гидро» 299 ms
/api/search empty     9 ms
```

Ранее на target:

```text
/api/scan/status    1–7 s
/api/search         ~1.25 s
```

Основной риск — `secondary_recovery_required()` выполняет
anti-join `documents LEFT JOIN document_family_members` на 154k
строк при polling. Нужен кэш/более дешёвый признак, иначе
UI-опрос статуса создаёт постоянную нагрузку.

## 4. Структура

```text
Python            360 файлов, 85 388 строк
JS/CSS/HTML        32 файла, 30 558 строк
docs + reports    317 файлов
БД                33 таблицы, 41 индекс
5 основных таблиц 14.6 GB
WAL               64 MB
```

Крупнейшие зоны:

| Файл | Строк | Риск |
|---|---:|---|
| `dds_core/infrastructure/database.py` | 1441 | схема + миграции в одном модуле |
| `dds_web/bootstrap/supervisor.py` | 1167 | lifecycle/runner |
| `dds_core/application/scan_orchestrator.py` | 1079 | scan-координация |
| `dds_core/application/scan_pipeline.py` | 1047 | scan-конвейер |
| `dds_web/static/css/base.css` | 4527 | накопленные override-слои |
| `dds_web/static/js/search.js` | 1867 | UI-логика поиска |
| `dds-main.bundle.js` | 11 911 | generated, не редактировать |

Это не архитектурные нарушения, но зоны повышенной стоимости
изменений. CSS особенно склонен к дублям/специфичности; тест
`test_no_exact_duplicate_rules` это уже ловит.

## 5. Технический долг

### Два matcher-пути

```text
application/native_file_matcher.py   — legacy/shadow
domain/dwg_pdf_matching.py           — v1
```

Переходный период оправдан feature flag, но после стабилизации v1
один из путей нужно вывести из эксплуатации.

### Frontend-монолит

Весь JS собирается в один bundle без code splitting.
Для локальной сети это приемлемо, но initial load и стоимость
изменений высоки. CSS содержит много последовательных override-блоков,
включая mobile-слой в конце файла.

### Исторические отчёты

`reports/` — 300+ файлов evidence. Это не runtime-код, но затрудняет
навигацию. Нужна политика архивации старых отчётов.

### Deployment

Target работает на 1.1.6/schema19, текущий release — 1.1.13.
Автоматического доступа к `C:\DDS\app` нет; cutover остаётся ручным.

## 6. Приоритеты

P1:

1. Убрать тяжёлый anti-join из polling `/api/scan/status`:
   кэш признака secondary или отдельный флаг в `scan_state`.
2. Пересчитать `/api/index/status`; состояние `unknown` при работающем
   поиске вводит в заблуждение.
3. Добавить performance-gate в CI (search/scan-status на staging DB).
4. Развести CSS на слои (base/components/mobile) и убрать override-хвосты.

P2:

5. Консолидировать legacy/v1 matcher после стабилизации.
6. Ввести политику архивации reports/.
7. Добавить code splitting bundle, если вырастет число модулей.

## 7. Проверка

```text
unit/API .......................... 1077 passed, 2 warnings
smoke/Playwright .................. 58 passed
ruff .............................. passed
mypy .............................. 216 files, strict
lint-imports ...................... 5 kept, 0 broken
vulture (80) ...................... passed
Markdown links .................... 167 files OK
```

## 8. Release

```text
dist/dds-1.1.13.zip
SHA-256: 82e371e36fa2ff976fe6fe62d6456c0c6deb59571af6ad018e81cb23bc7360b3
files: 210
verify: OK
```

## 9. Ограничение

Target недоступен; 1.1.13 не развёрнут. Архитектурные выводы
по production-нагрузке подтверждены локальной копией target,
а не свежим target-измерением.
