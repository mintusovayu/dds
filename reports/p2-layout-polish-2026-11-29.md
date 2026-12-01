# P2 layout polish: поиск, операции, фильтры

Дата: 2026-11-29
Статус: выполнено

## 1. Результаты поиска до статус-бара

Добавлен режим `body.search-panel-active`:

```text
.editor-content  → flex column
#panel-search    → flex: 1
#search-results-container → flex: 1
.card            → flex: 1
#search-results-wrapper → внутренний scroll
```

Проверка на viewport 1280×900:

```text
card bottom  = 876 px
status top   = 876 px
```

Пустого места между результатами и статус-баром нет.

Дополнительно число строк подгоняется под высоту:

```text
rows in test viewport = 11
wrapper clientHeight = wrapper scrollHeight = 635
pagination visible under table
card bottom = status top = 876
```

Пагинация вынесена из прокручиваемой таблицы и всегда видна.
Лишние строки, не помещающиеся на экран, убираются из текущего
рендера; следующая страница начинается с корректного offset.

Скриншот:

- `reports/layout-final.png`

## 2. Панель операций

Кнопки переведены на grid 2×2:

```css
.operations-panel__actions {
    display: grid;
    grid-template-columns: 1fr 1fr;
}
#operations-settings { grid-column: 1 / -1; }
```

«Проверить индекс» и «Проверить БД» занимают равную ширину,
«Настройки» — всю строку. Справа от «Проверить БД» пустоты нет.

Скриншот:

- `reports/operations-panel-final.png`

## 3. Фильтры

- кнопка «Сбросить фильтры» удалена;
- удалён `RESET_BUTTON_ID` и обработчик;
- удалён CSS `.sidebar--filters-inactive #btn-reset-filters`;
- поле «имя файла» поднято на место кнопки;
- функцию сброса выполняет чип «Сбросить всё».

Скриншот:

- `reports/local-filters.png`

## 4. Тесты

Добавлены/обновлены:

```text
test_search_results_card_fills_to_status_bar
test_operations_panel_opens_from_index
test_name_search_filter_and_persistence
test_filter_name_is_moved_up_and_reset_button_removed
test_command_palette_f2_fallback
test_search_results_are_fitted_to_viewport
```

Полный прогон:

```text
unit/API .......................... 1098 passed
smoke/Playwright .................. 74 passed
ruff .............................. passed
mypy .............................. 218 files, strict
Markdown links .................... 187 files OK
```

## 5. Release

```text
dist/dds-1.1.36.zip
SHA-256: 52ca2ac02e828bfa7f66ad68429f376c8489aff9ed3f54fa2ed45a2a5e6b1dc9
files: 218
verify: OK
```

Загружен на target:

```text
D:\doc\DDS_CUTOVER\dds-1.1.36.zip
```

Target онлайн, но `C:\DDS\app` недоступен — production изменится
после ручного deploy.

## 6. Локальная проверка

```text
http://127.0.0.1:8012
asset query: ?v=p0-ux-3
```

Палитра открывается:

```text
F2
Ctrl+Alt+Shift+K
```

Коммит не создавался.
