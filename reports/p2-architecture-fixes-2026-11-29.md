# P2: консолидация, архивация и code splitting

Дата: 2026-11-29
Статус: P2 завершён

## 1. Native-форматы: единый источник

Добавлен доменный модуль:

```text
dds_core/domain/native_formats.py
```

В нём:

- `NATIVE_FILE_EXTENSIONS`;
- `NATIVE_EXTENSION_PRIORITY`.

Используют:

```text
dds_core/domain/config.py
dds_core/application/native_file_matcher.py
```

Раньше список расширений и приоритет дублировались. Теперь
`.zip`, `.dwg`, office и остальные форматы задаются в одном месте.

Legacy и v1 matcher-стратегии сохранены: они решают разные задачи
(legacy — PDF→native, v1 — DWG→PDF + native selection) и управляются
feature flag. Удаление одной из них было бы изменением поведения,
а не рефакторингом. Общая часть — форматы/приоритеты — консолидирована.

## 2. Code splitting JS

Вместо одного `dds-main.bundle.js`:

```text
dds-core.bundle.js       408 KB  — core/search/document/UI
dds-settings.bundle.js   100 KB  — настройки
dds-app.bundle.js         75 KB  — инициализация приложения
```

Порядок загрузки:

```text
core → settings → app
```

`dds-main.bundle.js` удалён.
Build/check:

```bash
python tools/build_frontend_bundle.py --check
```

## 3. Архивация reports/

Созданы:

```text
reports/README.md
reports/archive/README.md
docs/reports-archive-policy.md
```

Политика:

- текущие и последние 90 дней — в `reports/`;
- старше — `reports/archive/YYYY/`;
- автоматического перемещения/удаления нет;
- перед перемещением — `python tools/check_markdown_links.py`.

Исторические evidence-файлы не перемещались, чтобы не сломать
ссылки и runbook.

## 4. Проверка

```text
unit/API .......................... 1081 passed, 2 warnings
smoke/Playwright .................. 58 passed
ruff .............................. passed
mypy .............................. 218 files, strict
vulture (80) ...................... passed
Markdown links .................... 173 files OK
perf gate ......................... 21 ms / 1500 ms
```

## 5. Release

```text
dist/dds-1.1.15.zip
SHA-256: e3e4bd4c8633a6f49d24b7ea8dda0ca285f92f7ee59d2d09e0a74dd46959f002
files: 214
verify: OK
```

## 6. Ограничения

- target `192.168.0.151` недоступен; 1.1.15 не развёрнут;
- target остаётся на 1.1.6/schema19;
- v1 matcher стабилизируется только после production-наблюдения.

## 7. Итог P2

P2-пункты закрыты:

- [x] единый native-формат/priority;
- [x] JS split на core/settings/app;
- [x] политика архивации reports/;
- [x] CI vulture/link-check/perf-gate;
- [x] тесты и release.

**P2 завершён.**
