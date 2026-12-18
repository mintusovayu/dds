# DDS stage 1 — векторный PDF/Office PDF viewport

Дата: 2026-12-19  
Базовая версия: 1.4.58  
Целевая версия: 1.5.0

## Реализовано

- `DdsPdfViewport` (`dds_web/static/js/pdf_viewport.js`) — общий PDF.js
  viewport для PDF и LibreOffice-generated Office PDF:
  - canvas-рендер страницы из PDF-векторов;
  - PDF.js text layer с выделением и копированием текста;
  - zoom/fit-width/fit-page/pan/state;
  - page navigation API;
  - highlight overlay;
  - free-pan transform, правая/средняя кнопка, Space+левая, drag по фону;
  - left drag по тексту выделяет текст;
  - отмена устаревших render задач;
  - reading mode;
  - PDF.js worker/CMaps/standard fonts/wasm.
- PDF: `document.js` переключает render-режим на PDF.js viewport; старый
  raster renderer сохранён как fallback.
- Office direct/archive: `native_preview.js` использует `pdf_url` и общий
  `DdsPdfViewport`; старые image-страницы являются fallback.
- Добавлен авторизованный `GET /api/documents/{doc_id}/preview.pdf`.
- Feature flag: `DDS_VECTOR_VIEWPORT` (env/config; default enabled; `0`/`false`
  отключает vector path). Smoke regression by default uses fallback; vector tests
  enable it explicitly.
- PDF.js 6.5.438 vendored under
  `dds_web/static/js/vendor/pdfjs/6.5.438/`, including worker, CMaps,
  standard fonts, wasm and license notices.
- `docs/third-party-notices.md` содержит PDF.js и subcomponent notices.
- `tests/smoke/conftest.py` default-выключает vector для старых regression
  тестов; новые vector tests включают его.

## Аспекты

- `documents_preview` -> `pdf-vector-viewport`;
- `search_retrieval` -> `vector-highlight-mapping`;
- `ui_experience` -> `pdf-selection-pan`;
- `ui_optimization` -> `pdf-vector-render`;
- `architecture_unification` -> `pdf-viewport-adapter`;
- `web_ui_shell` -> `pdfjs-local-assets`;
- `test_quality` — vector/fallback smoke tests.

## Проверки

- PDF vector: open, canvas, text selection (mouse), zoom, pan, highlight;
- PDF fallback: failed PDF source -> existing image renderer;
- Office vector: direct mock + LibreOffice PDF payload, page nav, text
  selection, zoom, state;
- Office fallback: failed PDF source -> image pages;
- static: vendor files/licenses, no CDN, adapter/feature wiring;
- existing full smoke/regression suite must remain green.

## Ограничения stage 1

- LibreOffice остаётся;
- WordCraft/GridCraft не подключены;
- semantic selection ячеек/объектов Office — stage 2;
- сканы без текста не получают текстовый слой;
- DWG viewer не переписывался.

## Проверки 1.5.0

```text
full pytest: 1948 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
version consistency: PASS
release verify: PASS
```

Добавлены проверки:
- PDF: mouse selection, zoom, pan, highlights, reading mode, fit,
  fullscreen, PNG fallback;
- Office: PDF.js direct/archive path (mock LO PDF), page navigation,
  selection, zoom, state, image fallback;
- static: vendored PDF.js assets/licenses, feature flag, adapter wiring.

## Релиз 1.5.0

```text
release:
8a358803734f649a8cc3c023ba69693db53576bffca4bc6bdd40b52a49180370

target:
dist/dds-1.5.0-target-deploy.zip
46bc0fe1c3c2dfe6353f5b3c7b24de9bcc4eb715be0ce81a2c8ab074b9a35428
```
