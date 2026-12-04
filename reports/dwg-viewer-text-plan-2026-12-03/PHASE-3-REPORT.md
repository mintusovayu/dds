# Phase 3 — Hatch engine: отчёт

Дата: 2026-12-04  
Статус: **выполнено**, готово к Phase 4.

## Задачи фазы

| Задача | Статус |
|---|---|
| Odd-parity clipping | done |
| Islands/holes | done |
| Pattern families | done |
| Pattern offsets/dashes | done |
| Gradient primitives | linear done; radial — Phase 4/5 |
| Golden hatch screenshot | done |

## Алгоритм

`dds_web/static/js/dwg_viewer.js`:

1. HATCH boundary loops (`fill_loops`/`hatch_loops`).
2. Pattern line family:
   - angle;
   - base;
   - normal offset / spacing;
   - dashes.
3. Пересечение линии с каждым edge всех loops.
4. Сортировка `t`, разбиение на интервалы **odd-even**.
5. Рисование только интервалов — дырки/острова исключены.
6. Solid fill — Canvas `fill("evenodd")`.
7. Gradient — линейный градиент по `fill_gradient.colors`.

## Golden test

`test_dwg_hatch_pattern_visual`:

- квадрат с отверстием;
- ANSI31-подобная линия 45°;
- baseline `tests/smoke/baselines/dwg-hatch.png`;
- проверка, что паттерн не заполняет отверстие.

## Проверки

```text
unit              1386 passed, 5 skipped
smoke             105 passed
Rust               6 passed
ruff / mypy / lint clean
bundle             актуален
app                127.0.0.1:8127  ready
```

## Оставшиеся ограничения

- логотип `13-logo-fill.png` всё ещё имеет остаточный артефакт
  (один boundary loop выходит за внешний контур);
- полный `.pat` library и все pattern families;
- радиальные/сферические gradients;
- очень сложные самопересекающиеся boundaries.

## Следующая фаза

Phase 4 — CTB/STB UI: ACI/lineweight применение, plot style select.
