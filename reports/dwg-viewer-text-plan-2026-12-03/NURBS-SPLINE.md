# NURBS-сэмплирование SPLINE

Дата: 2026-12-04

## Что было

SPLINE аппроксимировался полилинией по `fit_points` или
`control_points`. Для сложных подписей/кривых это давало ломаную.

## Что реализовано

В `scene.rs` добавлен de Boor evaluator:

```text
de_boor_point(control, weights, knots, degree, u)
```

Поддержано:

- degree ≥ 1;
- рациональные веса;
- clamped knot vector;
- fallback на `fit_points`, затем `control_points`;
- closed flag;
- дедупликация соседних точек.

`spline_points` сэмплирует:

```text
steps = clamp((n - 1) * 8, 32, 256)
```

то есть 32..256 точек на SPLINE в зависимости от числа control points.

## Результат

Подписи в SDD-004 стали гладкими; NURBS-кривые больше не ломаются
на control points.

Скриншот: [57-sdd004-nurbs-signatures.png](../phase-f-screenshots/57-sdd004-nurbs-signatures.png)

## Тесты

Rust:

```text
de_boor_samples_nurbs_line_and_rational_arc
```

Проверяет:

- degree-1 линию;
- рациональную дугу окружности (weights = 1/√2);
- некорректный вход.

Всего Rust-тестов: 9.

## Проверки

```text
unit              1395 passed, 5 skipped
smoke             109 passed
Rust               9 passed
ruff / mypy / lint clean
bundle             актуален
app                127.0.0.1:8151  ready
layout audit       10 docs / 42 layouts / 0 failures
schema             freshness OK
```

Release:

```text
dist/dds-1.2.13.zip
sha256 2bdae715d0b4d0b62203aea36b8a317be70b1c4380a0d42aed929b409a7f62f4
manifest 54ba5d74969b4bb208de91d35c050ade3d8ee8baafce7f23878f300ada062772
verify ok
```

## Ограничение

Сэмплирование равномерное по параметру, не адаптивное по кривизне.
Для очень длинных/изломанных SPLINE можно добавить arc-length
адаптацию, но для подписей и типовых кривых 32..256 точек достаточно.
