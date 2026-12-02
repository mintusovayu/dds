# Настраиваемый размер страницы результатов

Дата: 2026-12-02

## Поведение

Рядом с кнопкой «След. →» в пагинации документов и тегов добавлено
поле:

```text
[ авто ] /стр.
```

- пусто — автоматический размер по высоте viewport (как раньше);
- целое число 1..500 — фиксированное количество строк на страницу;
- при непустом значении поле получает тот же маркер
  `filter-applied`, что и поля фильтров: акцентная рамка, свечение,
  цвет текста;
- значение общее для документов и тегов;
- изменение сбрасывает страницу на 1 и перезапускает активный поиск;
- прямое изменение размера сохраняется при переходе между режимами.

## Реализация

- `search.js`: `pageSizeOverride`, `effectiveResultsPageSize`,
  `applyPageSize`, `pageSizeControlMarkup`, `bindPageSizeInput`;
- `tag_results.js`: использует общий `DDSResultsLayout`;
- `design.css`: `.page-size-field`, `.page-size-input`,
  `.page-size-input.filter-applied`;
- `tests/test_frontend_static.py`: проверка наличия контролов и
  стиля;
- page-size не влияет на keyset-cursor: смена размера начинает
  новую страницу 1.

## Проверка

Playwright, локальная копия schema30:

```text
документы:
  auto → 11 строк
  ввод 5 → 5 строк, filter-applied
  очистка → auto (12 строк)

теги:
  auto → 11 строк
  ввод 3 → 3 строки, filter-applied
```

Скриншоты:

- `reports/design-implementation-2026-12-02/renders/page-size-docs.png`
- `reports/design-implementation-2026-12-02/renders/page-size-tags.png`

## Релиз

`1.1.92` содержит page-size control и keyset-cursor. Схема БД не
меняется относительно 1.1.91 (schema 30).

## Target verification (1.1.92)

```text
target: 192.168.0.151:8000
ready: 200
schema: 30
app version: 1.1.92
themes: coffee, dark, green, nord, ocean
```

Documents:

```text
auto:        11 rows, no vertical overflow
input 5:     5 rows, filter-applied
next:        page 2, request contains cursor
clear:       auto restored
```

Tags:

```text
auto:   11 rows
input 3: 3 rows, filter-applied
```

API:

```text
next_cursor=true
second page disjoint=true
```

Screenshots:

- `reports/design-implementation-2026-12-02/renders/target-1.1.92-page-size-docs.png`
- `reports/design-implementation-2026-12-02/renders/target-1.1.92-page-size-tags.png`
- `reports/design-implementation-2026-12-02/renders/target-1.1.92-page-size-next.png`
