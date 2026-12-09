# Синхронизация задачи «фильтры внутрь панели поиска»

Дата: 2026-12-10  
Рендер: `reports/ui-search-panel-redesign.png`  
Goal: `goal-808d53f3-a999-4177-b0ad-31a96e65b21a`  
Revision: 14

## 1. Понимание задачи

Сейчас:

```text
app-container
  ├── aside#filters-sidebar      170px, всегда видима
  └── main.editor-area
        ├── tab-bar
        └── #panel-search
              └── #search-panel-card
```

Фильтры занимают постоянную левую колонку вне панели поиска, даже
когда открыта вкладка документа.

Требуется:

1. В режиме поиска убрать постоянную глобальную колонку фильтров.
2. Перенести фильтры **внутрь** панели поиска.
3. Панель поиска и результаты занимают всю ширину рабочего
   пространства — зону, отмеченную зелёным.
4. Всё окно поиска расширяется и занимает весь экран.
5. Вкладки документов, editable, DWG 3D/mesh, scan/statusbar и SSE
   не ломаются.

## 2. Предлагаемый layout

```text
fullscreen search workspace
  ├── search header (full width)
  │     logo / title / search input / Искать / star / sort / latest
  ├── body
  │     ├── filters rail 250px (inside search panel)
  │     │     WBS / Дисциплина / Тип / Имя / TORY-FD-AS / modes
  │     └── results area (flex: 1)
  │           chips / empty state / results / document cards
  └── statusbar
```

Ключевое:

- нет `aside#filters-sidebar` вне панели поиска;
- фильтры — часть `#panel-search`;
- поисковая строка начинается от левого края рабочей области;
- результаты занимают всю оставшуюся ширину;
- на 1920×1080 нет пустой колонки слева;
- на 390px фильтры — overlay-drawer.

## 3. Что сохраняется

- IDs:
  - `#search-input`
  - `#search-form`
  - `#filter-object`
  - `#filter-discipline`
  - `#filter-document-type`
  - `#filter-file-name`
  - `#filter-tqr-only`
  - `#filter-fd-only`
  - `#filter-as-only`
  - `#search-sort`
  - `#search-latest-only`
- autocomplete dropdowns;
- query/filter state;
- chips и «Сбросить всё»;
- shortcuts;
- темы;
- SSE/statusbar.

## 4. Синхронизация с A/B/C/D

| Направление | Влияние | Мера |
|---|---|---|
| A editable | Не менять API/данные | Только шаблон/CSS/JS |
| A archive | Не трогать | — |
| B supervisor | Отдельное приложение | Не менять |
| C telemetry/SSE | Statusbar/события не ломать | E2E |
| D preview/DWG | Вкладки документов сохраняются | Регрессионные тесты |
| A-08 lifecycle | JS cleanup после закрытия | Тест повторного открытия |
| B1 supervisor | Не затрагивается | — |

## 5. План E

### E1. Search shell

- `body.search-panel-active` или `data-search-mode`;
- `#filters-sidebar` скрывается на search-вкладке;
- `#panel-search` получает full-width/full-height;
- grid `app-container` переключается на одну колонку.

### E2. Filters rail

- фильтры переносятся в `#panel-search`;
- на desktop — встроенный rail 250px;
- на mobile — drawer;
- toggle, backdrop, Escape, focus trap, `aria-expanded`.

### E3. Search form

- input растягивается;
- `Искать`, star, sort, latest остаются в одной строке;
- reset появляется только при активных фильтрах.

### E4. Results

- chips под формой;
- results занимают всю ширину;
- пустое состояние и карточки не меняют API.

### E5. Accessibility

- `role=dialog` для mobile drawer;
- `aria-controls`, `aria-expanded`;
- focus return на toggle;
- keyboard-only сценарий.

### E6. Tests

- Playwright 1920×1080;
- Playwright 390×844;
- 7 тем;
- переключение search ↔ document tab;
- фильтры/сортировка/autocomplete;
- screenshot baseline;
- no horizontal scroll.

### E7. Release

- docs;
- bundle;
- version bump;
- release/target archive.

## 6. Риски

1. Дублирование `#filters-sidebar` и нового rail → два DOM с одинаковыми ID.
   Решение: один экземпляр фильтров, перенос через JS/CSS, без клонирования.
2. Autocomplete positioning внутри overflow-контейнера.
   Решение: portal/absolute с проверкой.
3. Мобильный drawer и существующий `mobile-filters-toggle`.
   Решение: переиспользовать toggle, изменить target.
4. Вкладки документов не должны получать search layout.
   Решение: класс только на `#tab-search`/`body`.
5. Высота редактора и statusbar.
   Решение: `min-height:0`, grid rows.

## 7. Критерий готовности

```text
1920×1080:
  filters внутри search panel
  search занимает всю ширину
  нет постоянной левой колонки
  нет horizontal scroll

390×844:
  filters drawer
  Escape/backdrop/focus trap
  search на всю ширину

Регрессии:
  document tab открывается как раньше
  editable/DWG не затронуты
  scan/SSE/statusbar работают
  pytest/smoke/node/ruff/mypy/lint/docs зелёные
```

## 8. Итог

Задача E добавлена в долговременную цель. Рендер показывает целевое
состояние: fullscreen search workspace, filters rail внутри панели,
search header и results на всю ширину.

## 9. Уточнение после ревью (v2)

Исходный рендер с полноэкранным header не принят: он убирал место для
вкладок документов.

Правильная трактовка:

```text
tab bar остаётся на месте
вкладка «Поиск» переезжает в левый угол
панель фильтров — компактная, высота по содержимому
панель фильтров видна только на вкладке «Поиск»
панель ввода поиска становится шире
при открытии документа фильтры скрыты, документ на всю ширину
```

Исправленный рендер:

```text
reports/ui-search-panel-redesign.png
```

Реализация:

- `#filters-sidebar` перенесён внутрь `#panel-search`;
- глобальный `<aside>` удалён из `base.html`;
- `.search-workspace` = filters + search-main;
- filters: 170px, `height:auto`, `align-self:flex-start`;
- search-main: `flex:1`;
- на мобильном filters снова `position:fixed`, z-index 2100,
  overlay-drawer;
- вкладка «Поиск» теперь начинается с левого края tab bar.

Проверка:

```text
pytest tests -q:
  1692 passed, 3 skipped, 0 failed
```
