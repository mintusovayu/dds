# DDS 1.4.57: сворачиваемая карточка тега и границы Office canvas

## Панель тегов

- `#tag-card` получила кнопку-заголовок `button.tag-card__header`;
- тело карточки вынесено в `.tag-card__body`;
- в заголовке используются те же SVG-иконка и шеврон, что у панели
  «Влияющие документы»: `M4 6h16M7 12h10M10 18h4` и `M9 18l6-6-6-6`;
- анимация `transform 160ms ease`: левая иконка из `-90deg` в `0`,
  шеврон из `0` в `90deg`;
- `aria-expanded`, `aria-controls`, `DdsControlState.setExpanded`;
- состояние запоминается по каноническому тегу в localStorage
  `dds.tag.card.open.<tag>`; по умолчанию карточка раскрыта;
- заголовок остаётся sticky, тело скрывается через `.tag-card__body`;
- модальная карточка остаётся раскрытой и без кнопки сворачивания.

## Office PDF/DOC/XLSX: границы холста

Причина:

- `.native-office-pdf__viewport` был ограничен `max-width:1100px` и
  `height:calc(100vh - 330px)`;
- `.native-office-pdf` имел padding/margin;
- fit-width дополнительно ограничивался 1100px;
- `.doc-native-surface` имел `overflow:auto`.

Исправлено:

- viewport растянут на весь видимый `.doc-native-surface`:
  `flex:1 1 auto`, `width:100%`, `min-height:0`, `max-width:none`,
  без margin;
- Office surface получил `overflow:hidden` и flex-контейнер;
- fit-width считается от фактической ширины viewport, fit-page — от
  фактической высоты; cap 1100 удалён;
- clipping теперь происходит только по реальному краю холста;
- сохранены transform free-pan, wheel zoom, high-DPI, состояние и
  страничная навигация.

## Аспекты

- `ui_optimization`: `tag-card-collapsible`;
- `ui_experience`: `panel-build-pattern`;
- `visual_design`: `shared-collapse-motion`;
- `documents_preview`: `office-pdf-canvas-boundary`;
- `test_quality`: smoke/static guardrails.

Тесты: `tests/smoke/test_tag_card.py`,
`tests/smoke/test_dwg_viewer.py` (Office canvas), static guardrails в
`tests/test_dwg_viewer_surface_contract.py`.
