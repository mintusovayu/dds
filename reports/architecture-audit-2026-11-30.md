# DDS: аудит кода и архитектуры

Дата: 2026-11-30
Версия: 1.1.49

## 1. Методика

Проверено:

- статический анализ Python: `ruff`, `mypy`;
- архитектурные контракты: `lint-imports`, architecture tests;
- граф импортов: `grimp` (179 файлов, 496 зависимостей);
- мёртвый Python-код: `vulture` (confidence 80 — чисто);
- JS: определения функций и реальные вызовы;
- CSS: селекторы и фактическое использование в HTML/JS;
- HTML/JS: пустые `href`, `src`, `action` и inline-обработчики;
- автоматы состояния поиска, палитры, фильтров, вкладок,
  операций, настроек и просмотра документа;
- unit/API и smoke/Playwright.

## 2. Главные результаты

### 2.1. Удалён мёртвый клиентский batch-путь

В `search.js` существовала цепочка:

```text
SearchAPI.fetchPagesBatch
_loadFirstPagesBatch
_applyBatchResult
snippetMap
```

`snippetMap` создавался, но **никогда не заполнялся**, поэтому
`_loadFirstPagesBatch` не мог быть вызван. Удалены:

- клиентский `fetchPagesBatch`;
- `_loadFirstPagesBatch`;
- `_applyBatchResult`;
- неиспользуемая карта `snippetMap`;
- комментарии, обещавшие несуществующую пакетную загрузку.

Серверный endpoint `/api/documents/pages/batch` оставлен — он
принадлежит API и может использоваться другими клиентами.

### 2.2. Удалены устаревшие обёртки поиска

После перехода на `SearchPanel` не использовались:

- `renderSavedInline()`;
- `_clearSavedSearches()`;
- `average()` в `connection_monitor.js`.

Удалены. Совместимый `_removeSavedSearch()` оставлен: он нужен
empty-state рендереру.

### 2.3. Удалён мёртвый CSS

Удалены селекторы старого интерфейса:

```text
.active-filters
.active-filters__list
.active-filter-chip
.active-filter-chip__remove
.search-save-btn
.search-save-status
.saved-searches-inline[hidden]
.saved-searches-inline__item
.saved-searches-inline__entry
.saved-searches-inline__remove
.saved-searches-inline__clear
```

Актуальные стили `.search-chip-row`, `.search-filter-chip`,
`.search-saved-chip` и `:disabled` сохранены.

Дополнительно удалены неиспользуемые CSS-селекторы:

```text
.text-muted, .text-center, .mt-*, .mb-*
.doc-action-btn, .doc-header-actions
.doc-fullscreen-open
.search-sort-menu li.is-highlighted
```

Проверка `vulture --min-confidence 80` по Python — без находок.
Проверка графа вызовов JS — без функций, у которых нет вызовов.

### 2.4. Убрано дублирование состояния фильтров

- чекбокс «Поиск по имени» и флаг `fileNameOnly` удалены;
- режим имени выводится из значения поля;
- `_applyState()` теперь централизованно вызывает
  `_notifyFilterChips()`;
- поэтому inline-сброс не остаётся после снятия режима «Фильтр» /
  «Содержание» или очистки имени.

### 2.5. Разорван type-only цикл домена

`models.py` импортировал `IEventBus` через barrel `interfaces.py`,
а `interfaces.py` импортирует модели. Тип-чекерный цикл:

```text
models → interfaces → models
```

заменён прямым импортом из `domain.event_bus`:

```text
models → event_bus → events
```

После изменения `grimp` показывает **0 циклов** и в `dds_core`, и в
`dds_web`.

## 3. Пустые ссылки

Найдено 7 исходных вхождений `href="#"`:

- строка результата поиска;
- ссылки пагинации;
- ссылки имени/ревизий карточки документа.

Все они являются JS-управляемыми действиями: обработчики вызывают
`preventDefault()` и открывают вкладку/страницу.
Пустых `src=""` и `action=""` нет.

Это не мёртвые ссылки, но технический долг: со временем их лучше
заменить на `<button type="button">` либо на ссылки с реальным
`href` и доступной ролью. Массовая замена сейчас не выполнялась,
чтобы не менять DOM-контракты и тесты карточки.

## 4. Автоматы состояния

| Автомат | Состояния | Статус |
|---|---|---|
| `SearchPanel` ★ | `empty`, `unsaved`, `saved` | явный, тесты |
| Имя файла | `normal`, `name-search`, `disabled` | выводится из значения |
| Inline-reset | `hidden`, `visible` | вычисляется из фильтров/режимов |
| Роли «Только» | 5 независимых checked/unchecked | без галочек, цветовой акцент |
| Строка поиска | `hidden`, `visible` | выводится из наличия чипов |
| Сохранённые чипы | `visible`, `fitted-out` | данные сохраняются, скрытие только визуальное |
| Пагинация/размер | `resultsPerPage` + `offset` | есть smoke-тесты |
| FilterCoordinator | стандартные фильтры, роли, режимы, имя | централизовано |
| Вкладки | search/document | `TabManager` |
| Палитра | `commands`, `saved` | явный `mode` |
| Операции | closed/open/job | события операций |
| Настройки | closed/open/section | DOM + renderer |
| Просмотр документа | render/text | `DocumentViewMode` |
| Тема/плотность | тема + comfortable/compact | localStorage + manager |
| Сканирование | idle/running/completed/error | SSE + ScanMonitor |

### Исправленные проблемы автоматов

1. **★ после удаления последнего сохранения.**
   `render()` возвращался до обновления звезды, когда строка чипов
   скрывалась. Теперь `updateSaveButton()` вызывается до early return.

2. **Звезда при вводе текста.**
   Добавлен `input`-обработчик, который пересчитывает
   `empty/unsaved/saved` без полной перерисовки панели.

3. **Выравнивание строк при пустом запросе.**
   `fitResultsToViewport` умел только уменьшать `resultsPerPage`.
   Добавлен динамический fetch-headroom (24…200 в зависимости от
   высоты окна), чтобы короткие строки фильтр-поиска и компактной
   плотности могли заполнить экран.

4. **Залипание inline-сброса.**
   Снятие режимов и очистка имени не уведомляли `SearchPanel`, поэтому
   кнопка сброса могла остаться. Теперь уведомление централизовано в
   `_applyState()`.

5. **Поиск по имени.**
   Единственный источник — значение поля; отдельный чекбокс и флаг
   `fileNameOnly` удалены.

### Остаточная сложность

Есть несколько источников истины:

- `FilterState` и значения полей DOM;
- `SearchState.currentQuery` и значение `#search-input`;
- `UIStateManager` и локальные состояния панелей;
- SSE-события и `ScanMonitor`.

Они синхронизируются обработчиками, но не сведены в один store.
Полный переход на единый state-store — отдельная задача: он затронет
вкладки, фильтры, SSE и документы и требует отдельного цикла
регрессионных тестов.

## 5. Дерево зависимостей

### Python

```text
dds_web → dds_core.application → dds_core.domain
dds_core.infrastructure → domain contracts
run.py / bootstrap → composition root
```

Проверки:

```text
Analyzed 179 files, 496 dependencies
Domain layer isolation ............. KEPT
Application layer isolation ........ KEPT
Infrastructure layer isolation ..... KEPT
Subprocess tasks isolation ......... KEPT
Subprocess tasks shallow imports ... KEPT
Contracts: 5 kept, 0 broken
```

`dds_web`: 54 модуля, 0 циклов.

В домене: 125 модулей, **0 циклов**. Ранее существовавшие type-only
циклы `models ↔ interfaces` разорваны прямым импортом `IEventBus`
из `domain.event_bus`.

### Frontend

Порядок бандлов:

```text
dds-core.bundle.js
  → filter_coordinator
  → search
  → search_panel
  → scan_monitor
dds-settings.bundle.js
dds-app.bundle.js
```

`search_panel.js` загружается после `search.js`, поэтому использует
публичный `SearchModule`, а не приватные функции. Циклов JS-модулей
нет.

## 6. Архитектурные отклонения

1. `B008` в FastAPI-роутерах (`File(...)` в default) — осознанный
   паттерн FastAPI, не дефект.
2. `href="#"` — технический долг, см. раздел 3.
3. Дублирование источников состояния UI — см. раздел 4.
4. Публичные методы protocol-классов, помеченные vulture как
   «неиспользуемые», не удалялись: это контракты домена.

## 7. Проверки

```text
unit/API .......................... 1109 passed
smoke/Playwright .................. 86 passed
ruff .............................. passed
mypy .............................. 217 files, strict
lint-imports ...................... 5/5 contracts kept
```

Добавлены/обновлены тесты:

- удалённый batch-путь и старые обёртки отсутствуют;
- старые CSS-селекторы отсутствуют;
- динамический fetch-headroom;
- `★`: empty → unsaved → saved → unsaved → empty;
- удаление чипа в панели и палитре;
- заполнение экрана при поиске только по фильтрам;
- палитра «История запросов»;
- позиция ★ после «Искать» до input;
- переходы режима имени без чекбокса;
- два ряда ролей и отсутствие видимых чекбоксов;
- исчезновение inline-сброса после снятия режима/имени;
- отсутствие type-only цикла `models → interfaces`.

## 8. Release

```text
dist/dds-1.1.49.zip
SHA-256: 56de3590b95788f745a032270874718cfed3d038571af10e44586bc86984b0ea
files: 219
verify: OK
```

Загружен на target:

```text
\\192.168.0.151\Share\DDS_CUTOVER\dds-1.1.49.zip
```

Карточка документа не менялась.
Коммит не создавался.
