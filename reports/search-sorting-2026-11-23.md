# Этап: сортировка поиска и только последние ревизии

Дата: 2026-11-23

## 1. UX

В основной форме поиска добавлены:

- select сортировки без подписи «Сортировка»;
- checkbox «Новейшие ревизии» справа от select;
- select является продолжением строки поиска;
- дата последнего изменения под именем файла.

Финальный вид:

```text
поисковая строка  ...
select            175 px, фон = фон фильтров
checkbox          справа
подпись           только новые
                  ревизии
высота строки     40 px
карточка          70 px (не расширяется)
```

Варианты:

```text
По релевантности
Сначала новые
Сначала старые
По алфавиту А–Я
По алфавиту Я–А
```

## 2. API

```text
GET /api/search?sort=...&latest_only=true
```

- `sort` валидируется, неверное значение → 422;
- `latest_only` булев;
- ответ содержит `sort`, `latest_only`,
  `results[].last_modified`.

## 3. Backend

`SearchFilters` расширен:

```python
sort_by: str = "relevance"
latest_revisions_only: bool = False
```

`FTS5SearchBackend`:

- сортирует q1 до `LIMIT/OFFSET`;
- для пустого запроса сохраняет сортировку;
- q2 добавляет `last_modified` в результат.

Latest-фильтр:

- official-документ остаётся только самый новый в семье;
- AS/FD/TQR и не-семейные документы сохраняются.

## 4. Реальная проверка

```text
q=гидро, date_desc:
total 30
первые даты 2026-09-11, 2026-09-11, 2026-07-13

q=гидро, name_asc:
total 30

q=гидро, latest_only:
total 29
```

UI:

```text
rows 16
date 11.09.2026
count Документов: 29
```

Пустой запрос:

```text
latest_only total 23 455, 0.527 с
name_asc total 41 395, 0.113 с
```

## 5. Тесты

Добавлены:

```text
test_search_sorts_by_date_and_name
test_latest_revisions_only_keeps_newest_official
test_search_sort_and_latest_params_reach_backend
test_search_sort_and_latest_controls (smoke)
```

Результат:

```text
unit/API .................................. 1016 passed, 2 warnings
smoke ..................................... 43 passed
ruff ...................................... passed
mypy ...................................... 202 files, strict
```

## 6. Ограничения

- latest определяется по `last_modified`, не по ревизии;
- AS/FD/TQR не скрываются;
- сортировка по имени использует путь, не basename;
- текущая runtime-версия должна быть перезапущена
  с новым build hash.


## 7. Финальная полировка

По замечанию дизайнера:

- убрана подпись «Сортировка»;
- select сокращён до ширины option'ов (175 px);
- checkbox перенесён вправо от select;
- select выровнен по высоте 40 px с полем поиска;
- checkbox «Новейшие ревизии» находится в той же строке;
- карточка поиска не расширяется по высоте;
- на узких экранах controls переносятся, но не ломают карточку.

Скриншот:

`reports/search-sort-polish.png`


## 8. Финальная правка фона и подписи

- фон select приведён к фону полей фильтра:
  `var(--bg-input)`;
- `option` — `var(--bg-sidebar)`;
- native appearance отключён, добавлена собственная стрелка;
- подпись заменена на две строки:

```text
только новые
ревизии
```

- все слова строчные;
- checkbox выровнен по центру двухстрочной подписи;
- select и checkbox остаются справа от строки поиска;
- карточка не расширяется.

Скриншот:

`reports/search-sort-final.png`


## 9. Исправление фона списка сортировки

Причина: нативный popup `<select>` в Chromium/Linux игнорирует
`option background-color` и рисуется системным цветом, поэтому
фон списка отличался от полей фильтра.

Решение:

- select заменён на кастомный popup (`button` + `listbox`);
- нативный `<select>` оставлен скрытым для JS-совместимости;
- select-trigger и popup-меню используют `var(--bg-input)`;
- проверено вычисленное значение:

```text
trigger  rgb(60, 60, 60)
menu     rgb(60, 60, 60)
filter   rgb(60, 60, 60)
```

Скриншот открытого списка:

`reports/sort-dropdown-custom.png`
