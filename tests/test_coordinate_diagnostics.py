"""Прямые тесты диагностики аномальной системы координат.

Покрываются:

- признаки OOB и Dominance;
- строгие пороги и настраиваемый aspect ratio;
- пустые/повреждённые страницы;
- дедупликация alias-токенов;
- защитные ветки ``transform_bbox`` /
  ``transform_bbox_for_rotation``.
"""

from __future__ import annotations

import math

import pytest
from dds_core.application.coordinate_diagnostics import (
    diagnose_word_index,
    transform_bbox,
    transform_bbox_for_rotation,
)
from dds_core.domain.models import WordEntry, WordIndex

_PAGE_W = 100.0
_PAGE_H = 200.0
_OOB = 0.05
_DOM = 0.7
_ASPECT = 2.0


def _entry(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    text: str = "word",
) -> WordEntry:
    return WordEntry(
        x0=x0,
        y0=y0,
        x1=x1,
        y1=y1,
        original=text,
        normalized=text,
        block_no=0,
        line_no=0,
        word_no=0,
    )


def _index(
    entries: list[WordEntry],
    *,
    width: float = _PAGE_W,
    height: float = _PAGE_H,
    rotation: int = 0,
    aliases: dict[str, list[WordEntry]] | None = None,
) -> WordIndex:
    by_normalized = dict(aliases or {})
    for entry in entries:
        by_normalized.setdefault(entry.normalized, []).append(entry)
    return WordIndex(
        by_normalized=by_normalized,
        by_line={(0, 0): entries},
        page_width=width,
        page_height=height,
        rotation=rotation,
    )


def _diagnose(
    entries: list[WordEntry],
    *,
    oob: float = _OOB,
    dom: float = _DOM,
    aspect: float = _ASPECT,
    **kwargs: object,
) -> tuple[bool, str]:
    return diagnose_word_index(
        _index(entries, **kwargs),
        text_oob_threshold=oob,
        text_dominance_threshold=dom,
        aspect_t=aspect,
    )


# ---------------------------------------------------------------------
# diagnose_word_index
# ---------------------------------------------------------------------


def test_normal_horizontal_page_is_not_transformed() -> None:
    entries = [_entry(10, 20, 30, 25), _entry(40, 20, 60, 25)]
    assert _diagnose(entries) == (False, "none")


def test_empty_page_is_not_transformed() -> None:
    assert _diagnose([]) == (False, "none")


def test_zero_page_dimensions_are_not_transformed() -> None:
    entries = [_entry(10, 20, 30, 25)]
    assert _diagnose(entries, width=0.0) == (False, "none")
    assert _diagnose(entries, height=0.0) == (False, "none")


def test_vertical_dominance_is_medium_confidence() -> None:
    entries = [_entry(10, 20, 15, 60) for _ in range(8)]
    assert _diagnose(entries) == (True, "medium")


def test_oob_only_is_medium_confidence() -> None:
    entries = [_entry(90, 20, 120, 25)] * 8
    assert _diagnose(entries) == (True, "medium")


def test_oob_and_vertical_is_high_confidence() -> None:
    entries = [_entry(95, 20, 105, 60) for _ in range(8)]
    assert _diagnose(entries) == (True, "high")


def test_square_words_do_not_contribute_to_dominance() -> None:
    entries = [_entry(10, 20, 20, 30)] * 8
    assert _diagnose(entries) == (False, "none")


def test_zero_area_words_do_not_contribute() -> None:
    entries = [_entry(10, 20, 10, 20)] * 8
    assert _diagnose(entries) == (False, "none")


def test_oob_threshold_is_strict() -> None:
    # 1 из 20 = ровно 0.05; сигнал не должен сработать.
    entries = [
        _entry(90, 20, 120, 25),
        *[_entry(10, 20, 30, 25) for _ in range(19)],
    ]
    assert _diagnose(entries) == (False, "none")
    assert _diagnose(entries, oob=0.049) == (True, "medium")


def test_dominance_threshold_is_strict() -> None:
    # 7 вертикальных из 10 = ровно 0.7; сигнал не должен сработать.
    entries = [
        *[_entry(10, 20, 15, 60) for _ in range(7)],
        *[_entry(20, 20, 40, 25) for _ in range(3)],
    ]
    assert _diagnose(entries) == (False, "none")
    assert _diagnose(entries, dom=0.69) == (True, "medium")


def test_custom_aspect_ratio_changes_classification() -> None:
    entries = [_entry(10, 20, 20, 35)] * 8
    assert _diagnose(entries) == (False, "none")
    assert _diagnose(entries, aspect=1.0) == (True, "medium")


def test_alias_entries_are_deduplicated() -> None:
    normal = [_entry(10, 20, 30, 25) for _ in range(20)]
    oob = _entry(90, 20, 120, 25)
    index = _index(normal, aliases={oob.normalized: [oob], "alias": [oob]})
    assert diagnose_word_index(
        index,
        text_oob_threshold=_OOB,
        text_dominance_threshold=_DOM,
        aspect_t=_ASPECT,
    ) == (False, "none")


def test_rotation_does_not_change_diagnostic_result() -> None:
    entries = [_entry(10, 20, 15, 60)] * 8
    assert _diagnose(entries, rotation=90) == _diagnose(entries, rotation=0)


# ---------------------------------------------------------------------
# transform_bbox
# ---------------------------------------------------------------------


def test_transform_bbox_formula() -> None:
    assert transform_bbox((10, 20, 30, 25), 100) == (20, 70, 25, 90)


@pytest.mark.parametrize(
    "bbox",
    [
        (30, 20, 10, 25),
        (10, 25, 30, 20),
        (10, 20, 10, 25),
        (10, 20, 30, 20),
    ],
)
def test_transform_bbox_invalid_input_is_returned(
    bbox: tuple[float, float, float, float],
) -> None:
    assert transform_bbox(bbox, 100) == bbox


@pytest.mark.parametrize(
    "bbox",
    [
        (math.nan, 20, 30, 25),
        (10, math.inf, 30, 25),
    ],
)
def test_transform_bbox_non_finite_input_is_returned(
    bbox: tuple[float, float, float, float],
) -> None:
    assert transform_bbox(bbox, 100) == bbox


def test_transform_bbox_non_finite_page_height_is_returned() -> None:
    bbox = (10, 20, 30, 25)
    assert transform_bbox(bbox, math.nan) == bbox


def test_transform_bbox_invalid_page_height_is_returned() -> None:
    bbox = (10, 20, 30, 25)
    assert transform_bbox(bbox, 0) == bbox
    assert transform_bbox(bbox, -1) == bbox


# ---------------------------------------------------------------------
# transform_bbox_for_rotation
# ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rotation", "expected"),
    [
        (0, (20, 28, 107, 69)),
        (360, (20, 28, 107, 69)),
        (90, (231, 20, 272, 107)),
        (180, (193, 131, 280, 172)),
        (270, (28, 93, 69, 180)),
        (-90, (28, 93, 69, 180)),
    ],
)
def test_rotation_bbox_matrix(rotation: int, expected: tuple[float, ...]) -> None:
    assert transform_bbox_for_rotation((20, 28, 107, 69), 300, 200, rotation) == pytest.approx(
        expected
    )


@pytest.mark.parametrize("rotation", [1, 45, 89, 91, 181, 269, 271])
def test_unknown_rotation_is_identity(rotation: int) -> None:
    bbox = (20, 28, 107, 69)
    assert transform_bbox_for_rotation(bbox, 300, 200, rotation) == bbox


@pytest.mark.parametrize(
    "bbox",
    [
        (107, 28, 20, 69),
        (20, 69, 107, 28),
        (20, 28, math.nan, 69),
    ],
)
def test_rotation_invalid_bbox_is_returned(
    bbox: tuple[float, float, float, float],
) -> None:
    assert transform_bbox_for_rotation(bbox, 300, 200, 90) == bbox


@pytest.mark.parametrize(("width", "height"), [(0, 200), (300, 0), (-1, 200)])
def test_rotation_invalid_dimensions_are_identity(width: float, height: float) -> None:
    bbox = (20, 28, 107, 69)
    assert transform_bbox_for_rotation(bbox, width, height, 90) == bbox


@pytest.mark.parametrize(
    "bbox",
    [
        (math.inf, 20, 30, 25),
        (10, 20, -math.inf, 25),
        (10, math.nan, 30, 25),
    ],
)
def test_rotation_non_finite_bbox_is_returned(
    bbox: tuple[float, float, float, float],
) -> None:
    assert transform_bbox_for_rotation(bbox, 300, 200, 90) == bbox


def test_rotation_overflow_is_returned() -> None:
    bbox = (10.0, -1e308, 20.0, 1e308)
    assert transform_bbox_for_rotation(bbox, 1e308, 1e308, 90) == bbox
