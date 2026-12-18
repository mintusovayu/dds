# Задание на рефакторинг: единый интерфейс просмотра PDF / DWG / Office

Статус: **проект, не выполнять до утверждения**  
База: DDS 1.4.53  
Дата: 2026-12-15

## 1. Цель

Устранить перекос между возможностями просмотра:

- PDF — `dds_web/static/js/document.js`;
- DWG — `dds_web/static/js/dwg_preview.js`;
- Office из LibreOffice (DOC/DOCX/XLS/XLSX, включая записи из архива) —
  `dds_web/static/js/native_preview.js`.

Целевое состояние: пользователь получает **один визуальный и поведенческий
язык управления просмотром** независимо от типа файла. Для всех трёх режимов
должны быть одинаково доступны масштаб, панорамирование, «по ширине»,
«вся страница», навигация по страницам/листам, клавиатура, полноэкранный
режим и корректные состояния элементов. Различия допустимы только в
специфичных для формата инструментах (слои DWG, чтение PDF и т.п.).

## 2. Аспектная оценка

### `ui_experience`

Сильные стороны:

- единые токены тем;
- контролы имеют `title`/`aria-label`;
- есть stateful-контролы с `aria-pressed`/`aria-expanded`.

Разрывы:

- три разных набора toolbar-разметки и CSS;
- кнопки масштаба/навигации в PDF, DWG и Office расположены по-разному;
- нет единого состояния disabled/active для пределов zoom;
- нет общего контракта «одинаковые подписи и порядок кнопок».

### `ui_optimization`

Сильные стороны:

- PDF и DWG уже имеют сильные жесты:
  - PDF: wheel zoom вокруг курсора, drag-pan, fit-width/page, режим чтения;
  - DWG: wheel zoom, drag-pan, клавиатура, layout select, слои.

Разрывы:

- в Office PDF нет wheel zoom, drag-pan, клавиатурного масштабирования;
- кнопочный toolbar Office появился в 1.4.53, но это отдельный контрол;
- DWG не имеет явных «По ширине»/«Вся страница»/reset;
- единого пути к одной возможности нет: три toolbar-а и три контроллера.

### `documents_preview`

- PDF-контроллер (`document.js`) умеет zoom/pan/fit/page/reading.
- Office PDF (`native_preview.js`) в 1.4.53 показывает одну страницу и имеет
  собственный pager/zoom/fit, но **не имеет** wheel zoom, drag-pan и
  клавиатурных жестов; это худший из трёх режимов.
- Архивные Office-записи используют тот же `renderPdfPages`, значит дефект
  воспроизводится и для архива.
- PDF-навигация `doc-nav-controls` и Office-toolbar — разные компоненты;
  в native-режиме PDF-контролы скрываются, но это обход, а не единая модель.

### `dwg_viewer`

- DWG имеет собственные zoom/pan, layout select, слои, gray/overlay.
- Его toolbar вертикальный и не совпадает с PDF/Office.
- Нельзя потерять: tile-кэш, слои, overlay, производительность.

### `web_ui_shell` / `architecture_unification`

- `document.js`, `native_preview.js` и `dwg_preview.js` содержат разные
  реализации zoom/pan и разные toolbar-разметки.
- Нет общего контракта «viewport interaction».
- Новый refactor должен вынести общие части и оставить адаптеры рендера.

### `visual_design`

- Нужны общие классы/токены toolbar-а и страницы; сейчас визуально три
  разных компонента.

### `test_quality`

- Нужна матрица smoke-тестов: PDF × DWG × Office PDF, direct + archive;
- JS-тесты на математику zoom/pan и состояния кнопок;
- запрет регрессии «PDF controls работают только для PDF».

## 3. Матрица текущих возможностей

| Возможность | PDF | DWG | Office PDF (LO) |
|---|---|---|---|
| Страницы/листы | page pager + total | layout select | page pager + total |
| Кнопки zoom `−/+` | есть | есть | есть |
| Zoom label/reset | есть | нет | label есть, reset нет |
| По ширине | есть | только auto-fit | есть |
| Вся страница | есть | нет | есть |
| Wheel zoom вокруг курсора | есть (в reading mode Ctrl+wheel) | есть | **нет** |
| Drag-pan | есть | есть | **нет** |
| Клавиатурный zoom/pan | частично | arrows, +/− | **нет** |
| Fullscreen | глобальная кнопка | своя кнопка | глобальная кнопка |
| Reading mode | есть | нет | нет |
| Высокое разрешение при zoom | 150 dpi + CSS | вектор | 150 dpi + CSS |
| Слои | — | right rail | — |
| Спец. инструменты | подсветка | gray/overlay/layers | — |
| Позиция toolbar | top global | left vertical overlay | own top bar |

Вывод: PDF — богатый, но PDF-специфичный; DWG — богатый, но со своим
языком; Office — минимальный и наиболее бедный. Единого интерфейса нет.

## 4. Целевой UX-контракт

### 4.1 Единый toolbar

Один компонент `ViewerToolbar` (общий DOM/CSS/состояние), размещаемый в
документной панели над областью просмотра. Все режимы используют его
слоты, даже если отдельные кнопки скрыты/отключены.

Порядок групп:

1. **Навигация**:
   - PDF/Office: `‹` / страница `N` из `M` / `›` (ввод номера);
   - DWG: layout select в том же слоте.
2. **Масштаб**:
   - `−`, значение zoom (кнопка сброса к 100%), `+`;
   - `По ширине`, `Вся страница`.
3. **Специфические инструменты режима**:
   - PDF: режим чтения (если сохраняется);
   - DWG: серый, наложение DWG/PDF, слои;
   - Office: пустой слот.
4. **Полноэкранный режим**:
   - одна кнопка в shell, одинаковая для всех поверхностей.

Требования:

- одинаковые иконки/подписи/aria/tooltips;
- `aria-pressed` для «По ширине»/«Вся страница»/«Страница»;
- `aria-disabled`/disabled на пределах zoom;
- единый focus-ring и размеры;
- отсутствие дублирующих toolbar-ов (PDF nav + Office toolbar + DWG tools
  не должны показывать одну и ту же возможность дважды).

### 4.2 Единые жесты

Для PDF, DWG и Office PDF:

- колесо мыши — zoom вокруг точки под курсором;
- drag левой/основной кнопкой — pan;
- `+`/`−` — zoom кнопками;
- `0` — сброс;
- `fit width` / `fit page` — соответствующий режим;
- стрелки — pan (где применимо);
- `PageUp/PageDown` — навигация по страницам/листам;
- pinch/двухпальцевый touch — поддержать или явно задокументировать
  ограничение;
- на пределах 25–400% (или 5–400% для PDF) — стабильное поведение;
- wheel не должен вызывать browser zoom;
- pan не должен выделять текст/изображение.

Исключение: режим чтения PDF. В нём колесо = вертикальная прокрутка,
Ctrl+колесо = zoom; это должно быть явно отражено в tooltip/состоянии.

### 4.3 Политика страниц/листов

- При открытии — fit width (для страниц) или fit (DWG).
- При смене страницы/листа:
  - если пользователь не менял zoom/pan — сохранять fit-режим;
  - если менял — сохранить ручной zoom/pan или сбросить к fit;
  - решение зафиксировать в behavior contract и тестах.
- Заголовочный `Страниц:` показывает активный документ/файл; при возврате
  к PDF восстанавливается PDF-число страниц.
- Office page URL должен учитывать zoom: высокое разрешение запрашивается
  лениво/с дебаунсом и кэшируется, а не только растягивается CSS.

### 4.4 Office PDF

- Использовать тот же viewport-контроллер и toolbar.
- Одна страница отображается в viewport; pan/zoom не должны менять
  геометрию страницы.
- Убрать отдельный самодельный toolbar после миграции.
- Для прямых и архивных Office PDF поведение одинаково.
- Fallback HTML/таблица (DOCX/XLSX без LibreOffice) не обязан получать
  canvas-zoom, но должен явно показывать, что это fallback-режим.

### 4.5 DWG

- Сохранить слои, tile-кэш, overlay, gray, layout select.
- Привести zoom/pan/fit к общему контракту.
- Layout select находится в слоте навигации общего toolbar.
- Нельзя менять Z-order слоёв и drag-and-drop.

### 4.6 PDF

- Сохранить текущие возможности: page nav, wheel zoom, pan, fit,
  reading mode, подсветку, кэш.
- Перевести toolbar и жесты на общий контроллер без регрессии.

## 5. Архитектурное решение

Рекомендуемый вариант — **общий controller + адаптеры**, без попытки
заменить рендеры:

- `dds_web/static/js/viewer_viewport.js` — общий контроллер жестов и
  состояния:
  - zoom/pan/fit/reset, limits, anchored zoom, pan drag, wheel, keyboard;
  - не знает про PDF/DWG/Office, работает через интерфейс адаптера.
- `dds_web/static/js/viewer_toolbar.js` — общий toolbar:
  - слоты navigation/zoom/mode/fullscreen;
  - отображает состояние контроллера;
  - не содержит логики PDF/DWG.
- `dds_web/static/css/viewer_controls.css` — визуальные классы toolbar.
- Адаптеры:
  - PDF: существующий `document.js` renderer, обёрнутый в viewport adapter;
  - DWG: `dwg_preview.js`, сохраняет canvas view и `dwg_zoom_math.js`;
  - Office: `native_preview.js`, page images и viewport.
- Состояние: один объект `ViewerState` (zoom, fitMode, page, pan), события
  для toolbar; запрещено дублировать состояние в трёх разных местах.

Аспектное владение:

- `ui_optimization` — `viewer_toolbar.js`, `viewer_viewport.js`,
  `viewer_controls.css`, единые жесты и раскладка;
- `documents_preview` — PDF/Office адаптеры, `document_workspace.js`,
  `native_preview.js`, page count/fallback;
- `dwg_viewer` — DWG адаптер, слои, tile-кэш, layout select;
- `ui_experience` — a11y, focus, aria, tokens, responsive;
- `visual_design` — компонентный язык и токены;
- `architecture_unification` — отсутствие дублирующих контроллеров;
- `test_quality` — матрица и guardrail-тесты.

Новые файлы должны быть добавлены в `architecture/aspects.yaml` и
поведенческие контракты до реализации.

## 6. Этапы работ

### Этап 0. Контракт и падающие тесты

- добавить JS-тесты на zoom/pan/fit/reset/keyboard;
- добавить smoke-матрицу PDF/DWG/Office direct/archive;
- зафиксировать новые invariants в behavior-файлах;
- тесты сначала должны падать на текущем 1.4.53.

### Этап 1. Общий контроллер и PDF

- реализовать `viewer_viewport.js`;
- вынести toolbar/состояние;
- перевести PDF на общий компонент, сохранив reading mode и подсветку.

### Этап 2. DWG

- перевести DWG на общий viewport/toolbar;
- сохранить слои, tile-кэш, gray/overlay, drag слоёв;
- layout select перенести в общий слот.

### Этап 3. Office PDF direct + archive

- подключить Office PDF к общему viewport;
- добавить wheel zoom, drag-pan, fit/reset, keyboard;
- реализовать высокое разрешение при zoom и кэш;
- сохранить одну страницу и собственный pager;
- синхронизировать header page count.

### Этап 4. Очистка и релиз

- удалить/скрыть старые toolbar-разметки и `doc-nav-controls` для
  не-PDF режимов;
- обновить board-тесты, статический guardrail, документацию;
- полный pytest, quality gates, aspects/behavior;
- версия/release/target bundle.

## 7. Обязательные тесты

### JS unit

- zoom в точку под курсором;
- ограничения min/max;
- reset/fit-width/fit-page;
- pan по указателю;
- keyboard;
- сохранение/сброс состояния при смене страницы;
- disabled/aria state.

### Smoke

Для каждого из PDF, DWG, Office PDF (direct и archive):

- toolbar содержит единый набор групп и подписи;
- wheel zoom меняет zoom и не является browser zoom;
- drag меняет pan;
- `По ширине`/`Страница`/reset работают;
- страницы/листы переключаются;
- keyboard shortcuts работают;
- на пределах zoom кнопки disabled;
- PDF/Office page count корректен, DWG показывает layout;
- в native/DWG нет stale PDF-контролов;
- Office PDF с архивом: pan/zoom и page navigation;
- Office PDF при zoom запрашивает/использует высокое разрешение;
- полноэкранный режим сохраняет toolbar/управление.

### Регрессии

- все текущие smoke (1926+);
- DWG layer order/drag, white ACI7, text after wipeout;
- PDF reading mode, highlights, pan/zoom;
- archive Office LibreOffice path;
- a11y focus/aria;
- темы и responsive.

## 8. Критерии приёмки

1. В PDF, DWG и Office PDF доступны одинаковые базовые действия:
   zoom, pan, reset, fit-width, fit-page, page/layout navigation.
2. Wheel zoom и drag-pan работают во всех трёх режимах; Office —
   в том числе для архивных записей.
3. Toolbar визуально и семантически один; режимные инструменты находятся
   в отдельной группе и не дублируют базовые.
4. Нет устаревших PDF-контролов в native/DWG; page count соответствует
   активному файлу.
5. Office PDF при zoom не ограничивается CSS-растяжкой 150-dpi картинки
   (ленивый запрос высокого DPI + кэш).
6. Все новые JS/smoke-тесты зелёные; полный pytest и quality gates зелёные.
7. Новые invariants и aspect-файлы обновлены; `check_aspects`,
   `check_behavior` зелёные.
8. Релиз получает новую версию, release/target archive проверены.

## 9. Не входит в задачу

- не встраивать LibreOffice UI и не редактировать документы;
- не менять извлечение DWG, scene contract и Rust sidecar;
- не менять архиватор, LibreOffice converter и backend endpoints без
  необходимости;
- не переделывать HTML/табличный fallback XLSX в canvas;
- не менять поиск, карточку документа и слои DWG, кроме их интеграции
  с общим viewport/toolbar.

## 10. Риски

- PDF `document.js` уже имеет сложный panning/reading/zoom; вынос может
  сломать подсветку/прокрутку;
- DWG tile-кэш и слои завязаны на `view`/`staticKey`; нельзя потерять
  производительность;
- Office high-DPI рендер увеличит нагрузку на LibreOffice/PDF pipeline;
  нужен дебаунс/кэш/ограничение;
- три режима имеют разные размеры страниц/координаты; общий контроллер
  должен работать через адаптеры, а не через общие пиксели.

## 11. Решения по умолчанию (подтвердить перед стартом)

1. Основной toolbar — один горизонтальный над viewport; DWG-вертикальный
   набор становится группой режимных инструментов.
2. Wheel zoom по умолчанию во всех режимах; в PDF reading mode —
   Ctrl+wheel и обычная вертикальная прокрутка.
3. При смене страницы сохраняется ручной zoom/pan; если пользователь не
   менял — сохраняется fit-width.
4. Office PDF получает high-DPI рендер при zoom; fallback HTML/таблица
   остаётся отдельным режимом.
5. Полноэкранный режим — один контрол на уровне document workspace.

После утверждения этого задания начинать с Этапа 0: сначала тесты и
контракты, затем миграция PDF → DWG → Office.

## 12. Подтверждённые решения (2026-12-15)

Пользователь подтвердил решения из раздела 11:

1. Единый горизонтальный toolbar над viewport.
2. Wheel zoom во всех режимах; PDF reading mode — Ctrl+wheel.
3. При смене страницы сохраняются ручной zoom/pan; без ручного — fit-width.
4. HTML/табличный fallback не получает canvas-zoom.
5. Один fullscreen-контрол на уровне document workspace.

## 13. DWG: обязательное сохранение всего toolbar-функционала

Требование пользователя: при переносе DWG в унифицированный viewport **ни один
существующий инструмент не должен исчезнуть**. Учитываются обе поверхности.

### Встроенный DWG во вкладке документа

- zoom in / zoom out;
- fullscreen;
- серый режим;
- наложение DWG/PDF и его slider;
- выбор листа (layout select);
- wheel zoom к курсору и drag-pan;
- клавиатура: `+`/`−`, стрелки;
- панель слоёв: видимость, «Только», drag-and-drop порядка.

### Полноэкранный DwgViewer

- выбор (`select`);
- панорама (`pan`);
- линейка (`ruler`);
- «Вписать чертёж» (`fit`);
- сброс измерения (`clear ruler`);
- калибровка масштаба;
- сброс калибровки;
- plot style (цвет/монохром/серый, CTB);
- выбор layout;
- zoom in / zoom out;
- поиск текста;
- слои: видимость, «Только», прозрачность (opacity), drag-and-drop;
- свойства выбранного объекта;
- клавиатурные сокращения (`V`, `H`, `M` и существующие).

В унифицированном viewport эти инструменты должны быть доступны в
отдельной DWG-группе toolbar (или в сохранённой mode-specific панели),
а не удалены ради единообразия. Базовая группа zoom/pan/fit/fullscreen
становится общей; DWG-специфичные инструменты остаются функционально
эквивалентными.

### Тестовые обязательства

Для каждого инструмента из списков выше:

- smoke-тест доступности и действия;
- сохранение aria/title/состояния (`aria-pressed`, disabled);
- проверка, что перенос не сломал слои, Z-order и существующие DWG
  регрессии (white ACI 7, text after wipeout, layer drag, overlay/gray);
- статический guardrail, запрещающий удаление DWG-инструментов из
  разметки или контроллера без явного решения.

Если часть полноэкранных инструментов должна остаться только в
полноэкранном `DwgViewer`, это должно быть явно зафиксировано; по умолчанию
принимается широкая трактовка: **весь перечисленный функционал сохраняется
и остаётся достижимым**.

## 14. Реализация 1.4.54 (план скорректирован по аспектам)

При реализации выбран менее рискованный вариант, сохраняющий
поведение существующих PDF/DWG-рендеров:

- **общий host** — `.doc-nav` в `.doc-nav-controls`;
- **общий набор классов и подписей** toolbar:
  `viewer-toolbar`, `doc-pager`, `doc-zoom-controls`, `doc-nav-btn`,
  `doc-page-jump`, `doc-zoom-value`, `doc-zoom-fit`;
- **PDF** использует существующий `DocumentRenderer.renderPageNavigation`,
  обёрнутый в общий `viewer-toolbar`;
- **Office PDF** переносит свою панель в `.doc-nav`, получает wheel zoom,
  drag-pan, keyboard, high-DPI запрос страницы и reset;
- **DWG** получает `renderToolbar`: layout select, zoom/fit/reset,
  zoom label, gray/overlay в общей группе; глобальный fullscreen
  используется вместо дублирующей кнопки; старый вертикальный toolbar
  скрыт. Слои, wheel/pan/keyboard, tile-кэш и порядок слоёв сохранены;
- **полноэкранный `DwgViewer`** не изменён и сохраняет весь свой набор
  инструментов (`select`, `pan`, `ruler`, `fit`, `clear`, `calibrate`,
  `plot style`, `search`, слои/opacity, свойства);
- общий fullscreen toolbar доступен и в полноэкранном режиме документа.

Полный вынос математики zoom/pan в единый контроллер отложен: риск
регрессии PDF reading mode / DWG tile-кэша выше выгоды от дублирования.
Функциональный контракт и общий DOM/CSS-контракт выполнены; адаптеры
контроллеров остаются mode-specific.

### Тестовое покрытие 1.4.54

- PDF: существующие wheel/pan/fit/page/reading тесты + переключение
  PDF↔DWG и восстановление PDF toolbar;
- DWG embedded: shared toolbar, layout select, zoom label, fit/reset,
  gray, overlay, wheel/pan, layers;
- DWG fullscreen: все инструменты панели и слои/opacity/search/plot;
- Office PDF direct/archive: toolbar host, page nav, zoom/fit/reset,
  wheel/pan, header page count, high-DPI request, одна страница;
- static guardrails: `tests/test_dwg_viewer_surface_contract.py`.

## 15. Доработка 1.4.55: единое состояние, free-pan и dead-code аудит

По результатам пользовательского тестирования 1.4.54:

- введён `DdsViewerState` (`dds_web/static/js/viewer_state.js`) — tab-scoped
  состояние PDF/DWG/Office, ключ «документ + режим + выбранный Office-контент»;
- PDF: режим возврата больше не сбрасывает pan/zoom, initial default —
  fit-width; page change сохраняет fit/zoom и сбрасывает pan;
- DWG: mode switch восстанавливает zoom/fit/pan/layout, layout change
  сохраняет zoom и центрирует новый лист; `Серый`/`Совмещение` снова
  icon-only;
- Office PDF: нативный scrollbar заменён transform free-pan, добавлены
  wheel zoom вокруг курсора, drag-pan, keyboard и восстановление состояния;
- dead-code аудит: удалены скрытый `.dwg-embed__tools`/footer, старые
  обработчики full/gray/overlay, `_updateFullButton`, `_fullscreenListener`,
  `onFullscreen`, `toggleFullscreen`, `_fillLayouts/_layouts`, старые
  native-toolbar CSS-селекторы и неиспользуемые части `DdsViewerState`.
  Полноэкранный `DwgViewer`/3D backend не удалялись.

Обязательные контракты: `ui_optimization` (`viewer-state-roundtrip`,
`viewer-free-pan`), `documents_preview` (`viewer-state-scope`),
`dwg_viewer` (`embedded-view-state`, `embedded-toolbar-icons`),
`ui_experience` (`stateful-icon-contract`).


Полный прогон 1.4.55: **1936 passed**, full smoke **174 passed**,
quality gates PASS, aspects 34/34, behavior 34/34.
Релиз: `bb8a82371c1883d27b573ef7c72d4f923c34c5774b043ee5fc4ab6cafb3dc5a5`.

## 16. Доработка 1.4.56: единая геометрия toolbar

Выполнено по аспектам `ui_optimization`, `ui_experience`,
`documents_preview`, `dwg_viewer`, `test_quality`:

- рамка панели перенесена на `.doc-nav-controls` и включает
  дополнительные функции PDF;
- pager/layout слева, zoom-группа справа через `margin-left:auto`;
- дополнительные функции (`doc-nav-checks` PDF, `.doc-viewer-tools` DWG)
  внутри рамки и правее zoom; у Office extra-слот пуст;
- удалён дублирующийся unified-toolbar CSS block;
- добавлены геометрические smoke-проверки для PDF/DWG/Office и
  статический guard на единственный блок CSS.


Полный прогон 1.4.56: **1936 passed**, quality PASS, aspects 34/34,
behavior 34/34. Релиз: `192f5cb1e3b4a736d4837f66170923dff48a5d3451891775f1452091eb388fea`.

## 17. Доработка 1.4.57: карточка тега и Office canvas

- `#tag-card` сворачивается до sticky-заголовка с иконкой/шевроном и
  160 ms анимацией как у «Влияющих документов»; состояние per-tag;
- Office PDF/DOC/XLSX viewport растянут на фактический
  `.doc-native-surface`; удалены max-width 1100px и фиксированная
  высота; free-pan clipping только по краю canvas;
- добавлены smoke-тесты `tests/smoke/test_tag_card.py` и проверки
  границ Office; static guards обновлены;
- аспекты `ui_optimization`, `ui_experience`, `visual_design`,
  `documents_preview`, `test_quality` обновлены и проверены.


Полный прогон 1.4.57: **1939 passed**, quality PASS, aspects 34/34,
behavior 34/34. Релиз: `6f4e9bf74bc4ae8bf91454bd5c04ae2200a2701b061948f8cdc1df7e38d13dd0`.

## 18. Доработка 1.4.58: релизная сборка tag-card

- найдена причина неработающего сворачивания: `base.css` не вошёл в
  релиз 1.4.57 (остался незакоммиченным), хотя новый JS уже был в HEAD;
- добавлен `DdsPanelToggle` с общими icon/chevron/анимацией и
  JS-управлением `hidden`/`aria-hidden`;
- добавлена сводка `Источники/Связи/Контекст` в свёрнутом состоянии;
- добавлен release gate на коммит CSS;
- аспекты обновлены: `ui_optimization`, `ui_experience`,
  `visual_design`.


Полный прогон 1.4.58: **1941 passed**, quality PASS, aspects 34/34,
behavior 34/34. Релиз: `c9ec208f73a9be048b0722b730a49b684b0941ce266c75c755cb944efb014c05`.

## 19. Этап 1 векторного viewport (1.5.0)

- добавлен `DdsPdfViewport` на PDF.js 6.5.438 с canvas/text layer/highlights/
  state/selection/pan;
- PDF и Office direct/archive используют его; LibreOffice остаётся converter;
- старые raster/image пути сохранены как fallback;
- добавлен `/api/documents/{doc_id}/preview.pdf`, feature flag
  `DDS_VECTOR_VIEWPORT`, vendored assets и license notices;
- обновлены aspect/behavior contracts и AGENTS;
- vector tests: PDF selection/zoom/pan/highlight/fallback, Office
  vector/fallback;
- stage 2 (WordCraft/GridCraft) не реализован — только adapter boundary.

Полный прогон 1.5.0: **1948 passed**, quality PASS, aspects 34/34,
behavior 34/34. Релиз: `8a358803734f649a8cc3c023ba69693db53576bffca4bc6bdd40b52a49180370`.
