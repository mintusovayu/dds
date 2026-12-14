# DDS: порядок слоёв в embedded DWG viewer

Версия: 1.4.50

## Причина несоответствия

Пользовательская вкладка документа использует `dwg_preview.js` и правую панель
`document_rail.js`, а не полноэкранный `dwg_viewer.js`. Изменения 1.4.48/1.4.49
были внесены только в полноэкранный viewer и в документной вкладке не были видны.

## Что изменено в embedded viewer

- `dwg_preview.js`:

  - порядок слоёв хранится и применяется перед отрисовкой;
  - начальный порядок вычисляется по `max(draw_order)`;
  - внутри слоя сохранено правило «текст последним»;
  - белые HATCH/ACI 7 больше не пропускаются на бумаге;
  - добавлен offscreen-кэш слоёв и live-компоновка при перетаскивании;
  - добавлены методы preview/commit/cancel порядка.

- `document_rail.js`:

  - drag-handle справа в каждой строке слоя;
  - индикатор места вставки;
  - отмена при выходе за панель, `Escape`/`pointercancel`.

- `document_workspace.js`:

  - события `dds:dwg-layer-order-*` подключены к preview;
  - мета-события больше не перезаписывают фактический порядок слоёв.

- CSS: ручка, drop-индикатор и состояние перетаскиваемой строки.

## Проверки

```text
full pytest: 1914 passed
quality gates: PASS
aspects: 34/34
behavior: 34/34
version consistency: PASS
release verify: PASS
```

Проверено в Chromium incognito: после обновления 1.4.50 в документной вкладке
видны drag-handle у строк слоёв и порядок «верх = frontmost».

## Release 1.4.50

```text
release:
137725c9f11d767a61aa6c65f12183fbc184b2085b8418991574a85c8e9931ed

target bundle:
7649f36377a96a51dc3077617eec7d763c74f22130721bb180fb9c6cfb40b3fc
```
