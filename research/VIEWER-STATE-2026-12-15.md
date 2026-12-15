# DDS 1.4.55: состояние вьюверов, free-pan и dead-code аудит

## Причины дефектов

- PDF-состояние жило внутри renderer: `renderPage()` сбрасывал pan и мог
  повторно применить fit после возврата из другого режима.
- DWG при повторном входе вызывал `fit()`.
- Office PDF использовал `overflow:auto` и `scrollLeft/scrollTop`, поэтому
  появлялся лишний scrollbar и не было свободного pan.
- `Серый`/`Совмещение` в общем DWG toolbar были текстными кнопками.

## Решение

- `DdsViewerState` — in-memory состояние вкладки: `fitMode`, `zoom`, `panX`,
  `panY`, `page/layout`, `readingMode`; отдельный ключ для выбранного
  Office-файла/архивной записи.
- Переключение режимов сохраняет точный вид; смена страницы/листа сохраняет
  fit/zoom и сбрасывает pan; смена Office-контента сбрасывает в fit-width.
- PDF initial default — fit-width; `renderPage` читает состояние до рендера и
  применяет его после загрузки страницы.
- DWG имеет `restoreViewState()` и сохраняет состояние при zoom/pan/fit/layout.
- Office PDF переведён на transform-free-pan: `overflow:hidden`, pan по
  `translate(panX, panY)`, wheel zoom с anchor, drag/keyboard, high-DPI.
- DWG gray/overlay — icon-only с `title`, `aria-label`, `aria-pressed`;
  активное состояние — `.is-active`/accent.

## Dead-code аудит

Удалено:

- скрытые `.dwg-embed__tools`, `.dwg-embed__footer`, `.dwg-embed__layout-select`
  и их CSS;
- old embedded full/gray/overlay handlers, `_updateFullButton`,
  `_updateGrayButton`, `_fullscreenListener`, `onFullscreen`;
- `DdsWorkspace.toggleFullscreen` (больше не использовался);
- `_fillLayouts/_layouts` embedded DWG;
- неиспользуемые `DdsViewerState.clear/modeForView`;
- устаревшие native-office-toolbar CSS-селекторы.

Сохранено намеренно: полноэкранный `DwgViewer`, все его инструменты, порядок
слоёв/opacity/plot/search/calibration, а также 3D/mesh backend.

## Aspect-аудит качества

Проверены аспекты: `ui_optimization`, `ui_experience`,
`documents_preview`, `dwg_viewer`, `architecture_unification`,
`test_quality`. Обновлены behavior-инварианты и `AGENTS.md`.

## Тесты

- PDF: mode round-trip, page change policy, initial fit-width, wheel/pan/fit;
- DWG: mode round-trip, layout change policy, icon-only controls, full toolset,
  layers/opacity/plot/search;
- Office: free-pan без scrollbar, wheel/keyboard, high-DPI, page change policy,
  archive round-trip;
- static guardrails: state markers, absence of old embedded toolbar/dead code.

Полный прогон: см. итоговый отчёт релиза 1.4.55.

## Проверки 1.4.55

```text
full pytest: 1936 passed
full smoke: 174 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
version consistency: PASS
release verify: PASS
```

## Релиз 1.4.55

```text
release:
bb8a82371c1883d27b573ef7c72d4f923c34c5774b043ee5fc4ab6cafb3dc5a5

target:
dist/dds-1.4.55-target-deploy.zip
3b4e2c07e02b07b174ed250d1031bca74d11edd85b2d22b501247293b23ff2ee
```
