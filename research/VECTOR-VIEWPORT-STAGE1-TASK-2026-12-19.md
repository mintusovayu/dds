# DDS: задание на этап 1 — полноценный векторный viewport PDF/Office через LibreOffice PDF

Статус: готово к выполнению  
Дата: 2026-12-19  
Базовая версия: 1.4.58  
Целевой релиз: следующий minor (не ниже 1.5.0; версия фиксируется в релизном коммите)

## 1. Цель этапа

Сделать общий клиентский viewport для:

- PDF-документов;
- DOCX/XLSX и других Office-файлов, которые LibreOffice преобразует в PDF;
- прямых Office-файлов и записей внутри архивов.

Viewport должен:

- использовать векторный источник PDF (PDF.js), а не готовые PNG-страницы;
- поддерживать текст-слой, выделение и копирование текста;
- поддерживать масштабирование без фиксированного DPI, fit-width/fit-page, pan и навигацию;
- сохранять существующие toolbar, состояние, поиск/подсветку, полноэкранный режим, архивный путь и все текущие функции;
- иметь надёжный fallback на текущий растровый рендер.

**LibreOffice на этапе 1 не удаляется.** Этап 2 (WordCraft/GridCraft и отказ от LibreOffice) в это задание не входит. Этап 1 обязан оставить чистый adapter-контракт, чтобы на этапе 2 можно было заменить источник Office без переписывания viewport.

## 2. Зафиксированные решения

1. **Рендерер:** PDF.js (Apache-2.0), pinned version, локальный vendoring. Не CDN.
2. **LibreOffice:** остаётся для DOCX/XLSX и архивных Office-файлов. Его PDF становится источником viewport.
3. **WordCraft/GridCraft:** не подключаются и не копируются на этапе 1.
4. **DWG:** существующий `DdsDwgPreview` и полноэкранный `DwgViewer` не переводятся на PDF.js; их функционал сохраняется.
5. **Архитектура:** общий `DdsPdfViewport`/PDF-source adapter; UI и toolbar не знают, откуда пришёл PDF.
6. **Страницы:** сохраняется постраничный режим (одна текущая страница), как сейчас. Continuous-режим — не цель этапа 1.
7. **Выделение и панорама:**
   - левый drag по тексту — выделение текста;
   - панорама — правая/средняя кнопка, Space+левая, drag по фону страницы;
   - поведение toolbar/клавиатуры не должно конфликтовать с выделением.
8. **Границы выделения:** этап 1 даёт выделение текста PDF/Office PDF и безопасных ссылок/аннотаций PDF.js. Семантическое выделение ячеек Excel, объектов Word, таблиц и DWG-сущностей — этап 2/отдельные задачи.
9. **Fallback:** старые страничные PNG/HTML-маршруты сохраняются и используются при ошибке/отключённом feature flag.
10. **Rollout:** новый путь включается feature flag/config. На этапе реализации допускается default off; после приёмки — default on для PDF и Office direct/archive с возможностью отката.

## 3. Текущая база

Сейчас:

- PDF-режим: `DocumentLoader`/`DocumentRenderer` (`dds_web/static/js/document.js`) запрашивает
  `/api/documents/{doc_id}/pages/{page}/render` и показывает `<img>`;
- Office: `document_preview.py` и `document_archive_preview.py` уже готовят LibreOffice PDF;
  `native_preview.js` получает страницы как изображения;
- в Office payload есть `pdf_url` для прямого и архивного Office;
- `DdsViewerState` уже хранит `fitMode`, `zoom`, `panX`, `panY`, `page` для PDF/Office;
- текущий PNG-рендер и high-DPI используют PyMuPDF;
- поиск/подсветка: серверные highlight boxes (`/pages/{page}/highlights`), накладываемые на страницу.

Этап 1 должен переиспользовать существующую PDF/LibreOffice-подготовку, не переделывая парсеры Office и не удаляя старые endpoints.

## 4. Scope этапа 1

### Входит

- PDF.js viewport для PDF;
- PDF.js viewport для Office PDF (direct и archive);
- общий adapter/viewport contract;
- text layer и выделение;
- zoom/pan/fit/state/fullscreen/page navigation;
- поиск/подсветка на vectоре;
- fallback и feature flag;
- серверный PDF view endpoint для PDF-документов (если текущий `/download` не подходит для inline/range);
- PDF.js assets, worker, CMaps, standard fonts, лицензии;
- тесты и документация/aspects.

### Не входит

- удаление LibreOffice;
- WordCraft/GridCraft, нативные DOCX/XLSX-парсеры;
- semantic selection ячеек/таблиц/объектов Office;
- выделение DWG-сущностей и переписывание DWG viewer;
- OCR сканированных PDF;
- редактирование, комментарии, аннотации;
- замена серверного поиска/индексации;
- continuous/multi-page прокрутка;
- изменение дизайна toolbar, tag-card, Office canvas, document card без необходимости.

## 5. Функциональные требования

### FR-1. Источники PDF

- PDF-документ должен отдаваться в браузер как PDF (inline, авторизованный, same-origin).
- Office direct: использовать существующий `editable/preview.pdf?file_id=...`.
- Office archive: использовать существующий `editable/archives/{archive_id}/entries/preview.pdf?path=...`.
- Для PDF-документов добавить/подтвердить view endpoint, например
  `GET /api/documents/{doc_id}/preview.pdf`, с корректным `Content-Type`.
- Проверить HTTP Range/ETag для больших PDF; если Range недоступен — зафиксировать это и
  обеспечить корректную загрузку; не ломать PDF.js.

### FR-2. PDF.js viewport

- Загружает PDF.js и PDF source; ошибки загрузки/парсинга показываются пользователю.
- Рендерит текущую страницу на canvas с учётом `devicePixelRatio`.
- Создаёт text layer поверх canvas.
- Поддерживает:
  - zoom (минимум/максимум конфигурируемые; не менее 400% на тестах);
  - wheel zoom вокруг курсора;
  - fit-width/fit-page;
  - pan;
  - next/prev/first/last/page input;
  - page count;
  - fullscreen;
  - reading mode (если он есть в текущем PDF-viewer);
  - keyboard shortcuts;
  - state restore.
- Рендер отменяется при быстром zoom/page switch; устаревший render не должен перезаписывать новый.
- Одна страница за раз; destroy освобождает worker/canvas/text layer.

### FR-3. Выделение текста и ссылки

- Левый drag по text layer выделяет текст; выделение работает в PDF и Office PDF.
- Выделенный текст можно скопировать стандартными средствами браузера.
- Selection не должно запускать pan.
- Pan сохраняется через правую/среднюю кнопку, Space+left, drag по фону.
- Text layer не должен перехватывать toolbar/кнопки.
- Ссылки/безопасные аннотации PDF.js должны оставаться кликабельными без перехода на
  недоверенные/внешние URL; внешние ссылки — только безопасным способом.
- Для сканов без текста допускается отсутствие selection; страница всё равно открывается.

### FR-4. Office через LibreOffice

- `native_preview.js` использует `pdf_url` вместо построения `<img>`-страниц по умолчанию.
- Работают direct DOCX/XLSX и archive записи.
- Сохраняются:
  - выбор файла/записи;
  - заголовочный счётчик страниц;
  - page nav;
  - zoom/fit/pan/state;
  - отсутствие лишнего scrollbar;
  - high-DPI/чёткий текст;
  - fullscreen.
- При отсутствии `pdf_url`, ошибке PDF.js или недоступности PDF используется существующий
  image/HTML fallback.
- Старые page-image endpoints не удаляются.

### FR-5. Поиск и подсветка

- Серверный поиск остаётся источником истины.
- Существующие highlight boxes должны накладываться на PDF.js-страницу и корректно
  масштабироваться при zoom/pan/fit.
- Подсветка не должна мешать выделению (`pointer-events`).
- Открытие результата поиска на нужной странице сохраняется.
- Для Office, если подсветка применяется, использовать тот же слой; если не применяется —
  не ухудшать текущее поведение.

### FR-6. State и toolbar

- Использовать `DdsViewerState`; не вводить второй независимый state.
- Сохраняются:
  - `fitMode`, `zoom`, `panX/panY`, `page`;
  - state per document/mode/selected Office content;
  - переключение PDF ↔ Office ↔ DWG без потери состояния;
  - fullscreen;
  - текущая геометрия toolbar и icon-only DWG-инструментов.
- PDF initial fit-width и Office initial fit-width сохраняются.
- `DdsViewerState` не должен зависеть от PDF.js как единственного renderer.

### FR-7. Reading mode и text mode

- Текстовый режим `Текст` остаётся серверным fallback'ом.
- Reading mode PDF должен продолжать работать (Ctrl+wheel, нативный скролл) и не ломать
  text layer/selection.
- Переключение render/text/reading не должно сбрасывать состояние некорректно.

### FR-8. Fallback и откат

- Feature flag/config переключает vector path.
- Fallback при:
  - ошибке загрузки PDF.js/worker;
  - повреждённом/зашифрованном PDF;
  - отсутствии `pdf_url`;
  - ошибке LO-конвертации;
  - неподдерживаемом браузере.
- Fallback должен восстанавливать текущий image-view без потери страницы/навигации.
- Старый путь не удаляется до завершения этапа 2.

## 6. Нефункциональные требования

### Производительность

- PDF.js worker; не блокировать UI.
- Один текущий page render; отмена устаревших render tasks.
- Lazy text layer; не строить все страницы сразу.
- Ограничить кэш страниц/памяти; destroy при закрытии вкладки.
- Замерить на корпусе: большие PDF, многостраничные PDF, LO PDF с большим XLSX/DOCX.
- Зафиксировать baseline: время первой страницы, zoom re-render, память; не допустить
  неприемлемой деградации относительно текущего PNG-режима.

### Безопасность

- PDF.js pinned и локальный; никаких CDN/remote requests.
- Отключить PDF JavaScript/eval; не загружать произвольные внешние ресурсы.
- Не раскрывать файловые пути; все PDF-URL только по doc/file id + auth.
- Внешние ссылки открывать безопасно; не выполнять их в контексте DDS.
- Не менять существующий LO conversion ради обхода security.
- Проверить CSP/worker/text-layer на практике.

### Доступность

- Text layer доступен для выделения и копирования с клавиатуры/мыши.
- Toolbar и page controls сохраняют `aria-label`, `aria-pressed`, focus.
- Fullscreen/reading/selection не ломают focus и Escape.
- Мобильные/узкие экраны не регрессируют.

### Лицензии и поставка

- PDF.js и его worker/CMaps/standard fonts — локально, с license/NOTICE.
- Учесть лицензии standard fonts/CMaps и добавить их в release/ATTRIBUTION.
- Никаких новых sidecar-бинарников на этапе 1.
- Работа офлайн; assets включены в release zip.
- Cache-busting PDF.js assets через build hash.

## 7. Архитектура и владение аспектами

| Аспект | Ответственность этапа 1 |
|---|---|
| `architecture_unification` | общий `DdsPdfViewport`/source adapter, отсутствие привязки UI к PDF.js, future native adapter |
| `documents_preview` | PDF/Office direct/archive источник, LO PDF, fallback, page count |
| `search_retrieval` | серверный поиск/подсветка, координаты highlight boxes, text layer mapping |
| `ui_experience` | selection/pan conflict, keyboard, reading, fullscreen, a11y, ошибки/загрузка |
| `ui_optimization` | worker, lazy render, отмена, память, размер bundle, performance |
| `visual_design` | text layer/selection/highlight CSS, читаемость zoom, шрифты |
| `web_ui_shell` | PDF.js assets, cache-busting, offline, license/NOTICE |
| `dwg_viewer` | только чтение/регрессия; DWG viewer не переписывается |
| `test_quality` | матрица тестов, baseline, fallback, security, release gates |

Перед изменениями выполнить `agent_context --aspect`, `check_aspects --aspect`,
`check_behavior --aspect`; behavior-контракты обновлять в том же изменении, что и код.

## 8. План реализации (milestones)

### M0. PoC

- PDF.js pinned + worker + CMaps/fonts.
- PDF direct и LO Office PDF.
- text layer, selection, zoom, fit.
- highlight overlay.
- замеры и проверка шрифтов/CJK/кириллицы.
- license/asset audit.
- решение по версии PDF.js и feature flag имени.

### M1. Контракт и источники

- `DdsPdfViewport` / `DdsPdfSource`.
- PDF preview endpoint + Range/ETag.
- feature flag/config.
- asset bundling and cache-busting.
- fallback points.
- state adapter.

### M2. PDF

- заменить `<img>`-страницу на PDF.js viewport.
- page nav/zoom/fit/pan/fullscreen/state.
- text layer/selection.
- reading mode.
- highlights.
- tests.

### M3. Office через LibreOffice

- `native_preview` на `pdf_url`.
- direct DOCX/XLSX и archive.
- page count, selected content, state.
- no-scrollbar/free-pan/fullscreen.
- fallback.
- tests.

### M4. UX, производительность, безопасность

- selection/pan conflict.
- keyboard/touch.
- lazy render/cancel/cache.
- large-file baseline.
- security/CSP/no-eval.
- accessibility.
- UI regression.

### M5. Rollout и релиз

- feature flag on/off test.
- PDF first, then Office direct/archive.
- full pytest, smoke, quality gates.
- aspects/behavior.
- release artifacts, target archive.
- rollback instructions.

## 9. Матрица обязательного тестирования

### Регрессия текущего функционала (не удалять/не скипать)

- весь существующий full pytest (baseline 1.4.58 — 1941 passed);
- smoke;
- PDF: text mode, reading mode, page nav, zoom/pan/fit/highlights;
- Office: direct/archive, page count, page nav, no scrollbar, free-pan, state;
- DWG: все embedded/fullscreen инструменты, слои, overlay, полноэкранный набор;
- toolbar geometry/icon-only controls;
- tag card collapse, Office canvas, document card, settings;
- search/tag results.

### Новые функциональные тесты

- PDF vector open: PDF.js loaded, page rendered.
- zoom/fit/pan/page/state/fullscreen.
- text selection (реальное `window.getSelection().toString()`).
- pan via right/middle/Space+left and drag on background.
- selection does not pan.
- link/annotation safety.
- reading mode selection/scroll.
- search highlight alignment after zoom/pan/fit.
- Office direct DOCX/XLSX, archive entry, selected file, page count.
- Office text selection and zoom/pan/fit/state.
- PDF scale at high zoom (e.g. 400%) and sharp text canvas.
- fallback: PDF.js disabled/failed, encrypted/corrupt PDF, missing `pdf_url`, LO failure.
- feature flag on/off.
- scanned PDF with no text layer.

### API/static/security

- PDF view endpoint auth/Range/ETag.
- Office `pdf_url` direct/archive.
- PDF.js worker/CMaps/fonts served locally; no CDN/remote.
- license/NOTICE files in bundle/release.
- eval/PDF JS disabled; safe external links.
- frontend bundle includes PDF.js assets; cache-busting.
- no path traversal; selected file rules.

### Производительность

- representative corpus: PDF 1/10/100+ pages, large Office PDF, text-heavy and scanned.
- first-page time, zoom re-render, page switch, memory.
- compare with baseline; fix queues/cancellation; thresholds agreed after M0.
- no server PNG render for default vector path; server load measured.

### Негативные/краевые

- rapid page/zoom switching;
- worker failure;
- font/CMap missing;
- password-protected/encrypted PDF;
- empty/corrupt PDF;
- large page dimensions;
- text selection across line/page boundaries;
- fullscreen/mobile/narrow viewport;
- mode switching while page render in progress;
- tab close during render.

## 10. Критерии приёмки этапа 1

- PDF и Office PDF (direct/archive) работают в векторном viewport.
- LibreOffice остаётся; WordCraft/GridCraft не подключены.
- Text layer и выделение/копирование работают в PDF и Office PDF.
- Zoom/fit/pan/page/state/fullscreen работают; нет регрессии текущих тестов.
- Поиск/подсветка корректны после zoom/pan/fit.
- Office state/page count/no-scrollbar/free-pan сохранены.
- DWG и его полный инструментарий не затронуты.
- Fallback на PNG/HTML работает; feature flag отключает vector path.
- Нет внешних CDN; лицензии/ассеты включены.
- Performance baseline измерен и принят.
- `check_aspects --check`, `check_behavior --check`, full pytest, smoke, quality gates
  зелёные; релиз собран.

## 11. Что запрещено

- Удалять LibreOffice на этапе 1.
- Подключать/копировать WordCraft/GridCraft.
- Удалять старые page-render endpoints до этапа 2.
- Переписывать DWG viewer или менять его инструменты.
- Менять текущий toolbar/tag-card/Office canvas/дизайн без необходимости.
- Терять существующие функции ради vector.
- Вводить отдельный state вне `DdsViewerState`.
- Использовать CDN или незафиксированную версию PDF.js.
- Оставлять новый код без behavior-контракта и тестов.
- Считать задачу выполненной без полного pytest и фактического отчёта.

## 12. Результаты (deliverables)

- PDF.js assets + license/NOTICE + pinned version.
- `DdsPdfViewport`/source adapter и feature flag.
- PDF preview endpoint/Range support.
- PDF/Office интеграция.
- Text/selection/highlight/reading/state.
- Fallback.
- Обновлённые behavior/aspects/AGENTS.
- Тесты, performance baseline, security/license проверки.
- Release/target archive и отчёт с фактическими результатами.
