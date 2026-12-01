# ADR-014: Render Cache and Rotation-Aware Highlight Coordinates

| Поле | Значение |
|---|---|
| Дата | 2026-11-17 |
| Автор | mintusovayu |
| Статус | accepted |
| Supersedes | — |
| Superseded-by | — |
| Связанные ADR | ADR-007 (frontend), ADR-013 (identifier search) |
| Фаза внедрения | 14 |

---

## Контекст

Измерения на реальных страницах корпуса:

- open+render PNG: p50 **93 мс** при 72 DPI, **259 мс** при 150 DPI,
  **348 мс** при 300 DPI; p95 — до 565 мс;
- каждый HTTP-запрос рендера заново открывал PDF;
- `WordIndex`: p50 10 мс, p95 98 мс; подсветка после индекса — ~0,1 мс;
- на повёрнутых страницах (90/180/270) PyMuPDF возвращает слова
  в **неразвёрнутой** системе координат. Старый `transform_bbox`
  был корректен только для 270°; для 90/180 подсветка смещалась.

## Решение

1. LRU-кэш готовых PNG (`PageRenderCache`) с ключом
   `(file_hash, page, dpi)`, по умолчанию 32 записи. Переиндексация
   меняет `file_hash`, поэтому старые изображения недостижимы.
2. Rotation-aware преобразование
   `transform_bbox_for_rotation`:
   - 90: `(W - y1, x0, W - y0, x1)`;
   - 180: `(W - x1, H - y1, W - x0, H - y0)`;
   - 270: `(y0, H - x1, y1, H - x0)`,
   где `W/H` — размеры уже повёрнутой страницы.
3. `HighlightsService` автоматически применяет rotation-mapping
   для 90/180/270 и возвращает `transform_confidence="rotation"`.
   Ручной `apply_transform=False` оставлен как аварийный обход.

## Последствия

- Повторное открытие страницы в пределах кэша не вызывает PyMuPDF;
  первый рендер остаётся тяжёлым (300 DPI ~350 мс).
- Подсветка на повёрнутых страницах корректна для всех четырёх
  ориентаций, а не только 270°.
- Кэш ограничен и числом записей (32), и byte-budget (128 МБ):
  большие PNG не могут занять всю память.
- Для rotation 0 авто-коррекция применяется только при `high`;
  `medium` возвращается, но координаты не сдвигаются автоматически.
- Невалидные нормализованные боксы отбрасываются.

## Ссылки

`dds_core/application/render_cache.py`,
`dds_core/application/coordinate_diagnostics.py`,
`dds_core/application/highlights_service.py`,
`dds_web/api.py`, `dds_web/lifespan.py`,
`tests/test_render_cache.py`, `tests/test_coordinate_rotation.py`.
