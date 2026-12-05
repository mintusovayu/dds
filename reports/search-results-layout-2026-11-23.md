# Динамическая ширина столбца документа

Дата: 2026-11-23

## 1. Что реализовано

- сервер возвращает `standard_name` для каждого результата;
- клиент вычисляет ширину столбца по самой длинной стандартной
  части имени на текущей странице;
- нестандартный хвост скрывается `...`;
- полное имя — в `title`;
- имя вертикально центрировано;
- дата абсолютно позиционирована внизу.

## 2. Стандартная часть

```text
1800-1410-214-DTL-001-3-AS001-0-очень_важный_документ.pdf
→ 1800-1410-214-DTL-001-3-AS001-0
```

Парсер покрывает обычные документы, AS/FD, TQR, A9PK/SGC.

## 3. Динамическая ширина

```text
width = max(250,
            max(standard_name width)
            + actions width
            + cell padding)
width = min(width, 0.55 * table width)
```

Фактическая проверка на обычных результатах:

```text
cell width  301 px
standard    «1800-0000-202-CAL-001-C»
```

## 4. Скриншот

`reports/search-results-dynamic.png`

## 5. Тесты

Добавлены:

```text
test_standard_part_of_construction_sheet
test_standard_part_of_plain_and_tqr
test_unknown_name_keeps_full_stem
test_search_standard_name_is_truncated_to_ellipsis
test_search_result_document_column_wide_and_centered
```

Smoke-тест с суффиксом проверяет:

```text
visible: 1800-1410-214-DTL-001-3-AS001-0...
title:   полное имя файла
width:   >= 290 px
```

Результат:

```text
unit/API .................................. 1019 passed, 2 warnings
smoke ..................................... 47 passed
ruff ...................................... passed
mypy ...................................... 202 files, strict
```

## 6. Ограничения

- ширина пересчитывается для каждой страницы;
- при стандартной части длиннее 55% таблицы имя переносится;
- fallback CSS 25% используется только до JS-расчёта.
