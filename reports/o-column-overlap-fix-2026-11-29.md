# ObjectCode: устранение наложения на T

Дата: 2026-11-29
Статус: исправлено

## 1. Причина

После разделения CSS на `base.css` и `responsive.css` supervisor
отдавал только `base.css` и `theme-*.css`.

`responsive.css` возвращал:

```text
404 {"detail": "asset not found"}
```

Поэтому mobile/override-правила, включая размеры O/T/A/F и
центрирование, не применялись. O оставался с шириной 20 px,
но значение `04a` при 10px bold выходило за content-box и
налезало на T.

## 2. Исправление

- supervisor разрешает отдачу `responsive.css`;
- O/T/A/F: 20 px desktop, 28 px mobile;
- `.search-object-code`: 9 px, центрирование, без переноса;
- значение `04a` теперь занимает ~15 px и не пересекает T.

Проверка:

```text
desktop: O header center = 481 px
         O value block  = 471..491 px
         text centered

mobile:  O cell 28 px, value 15.4 px, centered
```

Скриншоты:

- `reports/o-final-1280.png`
- `reports/o-final-526.png`

## 3. Тесты

```text
unit/API .......................... 1080 passed, 1 skipped
smoke/Playwright .................. 58 passed
ruff .............................. passed
mypy .............................. 218 files, strict
```

Добавлена проверка отдачи `responsive.css` supervisor-ом.

## 4. Release

```text
dist/dds-1.1.16.zip
SHA-256: 7d19b12c3298d4a11665cb5036824e7e180419f7347f88215694769758109b71
files: 214
verify: OK
```

## 5. Ограничение

Target недоступен; 1.1.16 не развёрнут.
Локальный DDS работает на:

```text
http://127.0.0.1:8012
version 1.1.16
schema 20
```
