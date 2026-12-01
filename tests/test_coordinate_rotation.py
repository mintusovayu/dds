"""Rotation-aware преобразование координат подсветки."""

from __future__ import annotations

import pytest
from dds_core.application.coordinate_diagnostics import (
    transform_bbox_for_rotation,
)
from dds_core.application.highlights_service import HighlightsService
from dds_core.domain.models import WordEntry, WordIndex


def _index(rotation: int) -> WordIndex:
    entry = WordEntry(
        x0=20.0,
        y0=28.0,
        x1=107.0,
        y1=69.0,
        original="TAG",
        normalized="tag",
        block_no=0,
        line_no=0,
        word_no=0,
    )
    return WordIndex(
        by_normalized={"tag": [entry]},
        by_line={(0, 0): [entry]},
        page_width=300.0,
        page_height=200.0,
        rotation=rotation,
    )


@pytest.mark.parametrize(
    ("rotation", "expected"),
    [
        (90, (231.0, 20.0, 272.0, 107.0)),
        (180, (193.0, 131.0, 280.0, 172.0)),
        (270, (28.0, 93.0, 69.0, 180.0)),
    ],
)
def test_rotation_bbox(rotation: int, expected: tuple[float, ...]) -> None:
    result = transform_bbox_for_rotation((20.0, 28.0, 107.0, 69.0), 300.0, 200.0, rotation)
    assert result == pytest.approx(expected)


def test_highlights_apply_rotation_automatically() -> None:
    highlights, applied, confidence = HighlightsService().search_highlights(_index(90), ["TAG"])
    assert applied is True
    assert confidence == "rotation"
    assert len(highlights) == 1
    assert highlights[0].x == pytest.approx(231.0 / 300.0)
    assert highlights[0].y == pytest.approx(20.0 / 200.0)


def test_manual_false_disables_rotation() -> None:
    highlights, applied, confidence = HighlightsService().search_highlights(
        _index(90), ["TAG"], apply_transform=False
    )
    assert applied is False
    assert confidence == "manual"
    assert highlights[0].x == pytest.approx(20.0 / 300.0)


@pytest.mark.parametrize(
    ("rotation", "applied", "confidence", "expected_x", "expected_y"),
    [
        (0, False, "none", 20.0 / 300.0, 28.0 / 200.0),
        (45, False, "none", 20.0 / 300.0, 28.0 / 200.0),
        (90, True, "rotation", 231.0 / 300.0, 20.0 / 200.0),
        (180, True, "rotation", 193.0 / 300.0, 131.0 / 200.0),
        (270, True, "rotation", 28.0 / 300.0, 93.0 / 200.0),
        (360, False, "none", 20.0 / 300.0, 28.0 / 200.0),
        (-90, True, "rotation", 28.0 / 300.0, 93.0 / 200.0),
    ],
)
def test_rotation_matrix_in_service(
    rotation: int,
    applied: bool,
    confidence: str,
    expected_x: float,
    expected_y: float,
) -> None:
    highlights, actual_applied, actual_confidence = HighlightsService().search_highlights(
        _index(rotation), ["TAG"]
    )
    assert actual_applied is applied
    assert actual_confidence == confidence
    assert len(highlights) == 1
    assert highlights[0].x == pytest.approx(expected_x)
    assert highlights[0].y == pytest.approx(expected_y)


def test_manual_true_with_rotation_keeps_rotation_geometry() -> None:
    highlights, applied, confidence = HighlightsService().search_highlights(
        _index(90), ["TAG"], apply_transform=True
    )
    assert applied is True
    assert confidence == "manual"
    assert highlights[0].x == pytest.approx(231.0 / 300.0)
    assert highlights[0].y == pytest.approx(20.0 / 200.0)


def test_manual_false_with_rotation_270_keeps_source_geometry() -> None:
    highlights, applied, confidence = HighlightsService().search_highlights(
        _index(270), ["TAG"], apply_transform=False
    )
    assert applied is False
    assert confidence == "manual"
    assert highlights[0].x == pytest.approx(20.0 / 300.0)
    assert highlights[0].y == pytest.approx(28.0 / 200.0)


def _anomalous_index(entries: list[WordEntry]) -> WordIndex:
    return WordIndex(
        by_normalized={"word": entries},
        by_line={(0, 0): entries},
        page_width=100.0,
        page_height=200.0,
        rotation=0,
    )


def test_auto_high_anomaly_flips_coordinates() -> None:
    entries = [
        WordEntry(
            x0=95.0,
            y0=20.0,
            x1=105.0,
            y1=60.0,
            original="word",
            normalized="word",
            block_no=0,
            line_no=i,
            word_no=0,
        )
        for i in range(8)
    ]
    highlights, applied, confidence = HighlightsService().search_highlights(
        _anomalous_index(entries), ["word"]
    )
    assert applied is True
    assert confidence == "high"
    assert len(highlights) == 8
    # transform_bbox: x = old y = 20..60, y = 200 - 105..200 - 95 = 95..105
    assert highlights[0].x == pytest.approx(20.0 / 100.0)
    assert highlights[0].y == pytest.approx(95.0 / 200.0)


def test_auto_medium_anomaly_does_not_flip() -> None:
    entries = [
        WordEntry(
            x0=10.0,
            y0=20.0,
            x1=15.0,
            y1=60.0,
            original="word",
            normalized="word",
            block_no=0,
            line_no=i,
            word_no=0,
        )
        for i in range(8)
    ]
    highlights, applied, confidence = HighlightsService().search_highlights(
        _anomalous_index(entries), ["word"]
    )
    assert applied is False
    assert confidence == "medium"
    assert highlights[0].x == pytest.approx(10.0 / 100.0)
    assert highlights[0].y == pytest.approx(20.0 / 200.0)


def test_manual_true_and_false_override_anomaly_detection() -> None:
    entries = [
        WordEntry(
            x0=95.0,
            y0=20.0,
            x1=105.0,
            y1=60.0,
            original="word",
            normalized="word",
            block_no=0,
            line_no=i,
            word_no=0,
        )
        for i in range(8)
    ]
    index = _anomalous_index(entries)
    _, applied_true, confidence_true = HighlightsService().search_highlights(
        index, ["word"], apply_transform=True
    )
    _, applied_false, confidence_false = HighlightsService().search_highlights(
        index, ["word"], apply_transform=False
    )
    assert (applied_true, confidence_true) == (True, "manual")
    assert (applied_false, confidence_false) == (False, "manual")


def test_empty_page_dimensions_return_no_highlights() -> None:
    index = _index(90)
    index = WordIndex(
        by_normalized=index.by_normalized,
        by_line=index.by_line,
        page_width=0.0,
        page_height=index.page_height,
        rotation=index.rotation,
    )
    assert HighlightsService().search_highlights(index, ["TAG"]) == ([], False, "none")


def _word_entry(x0: float, y0: float, x1: float, y1: float, text: str = "word") -> WordEntry:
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


def test_empty_and_blank_terms_are_ignored() -> None:
    index = _index(0)
    assert HighlightsService().search_highlights(index, ["", "   "])[0] == []


def test_unknown_term_is_ignored() -> None:
    index = _index(0)
    assert HighlightsService().search_highlights(index, ["absent"])[0] == []


def test_out_of_page_bbox_is_filtered() -> None:
    entry = _word_entry(200.0, 20.0, 250.0, 30.0, "outside")
    index = WordIndex(
        by_normalized={"outside": [entry]},
        by_line={(0, 0): [entry]},
        page_width=100.0,
        page_height=200.0,
        rotation=0,
    )
    assert HighlightsService().search_highlights(index, ["outside"])[0] == []


def test_zero_area_bbox_is_filtered() -> None:
    entry = _word_entry(10.0, 20.0, 10.0, 20.0, "zero")
    index = WordIndex(
        by_normalized={"zero": [entry]},
        by_line={(0, 0): [entry]},
        page_width=100.0,
        page_height=200.0,
        rotation=0,
    )
    assert HighlightsService().search_highlights(index, ["zero"])[0] == []


def test_phrase_requires_adjacent_word_numbers() -> None:
    first = WordEntry(
        x0=10,
        y0=20,
        x1=30,
        y1=25,
        original="alpha",
        normalized="alpha",
        block_no=0,
        line_no=0,
        word_no=0,
    )
    second = WordEntry(
        x0=40,
        y0=20,
        x1=60,
        y1=25,
        original="beta",
        normalized="beta",
        block_no=0,
        line_no=0,
        word_no=2,
    )
    index = WordIndex(
        by_normalized={"alpha": [first], "beta": [second]},
        by_line={(0, 0): [first, second]},
        page_width=100.0,
        page_height=200.0,
        rotation=0,
    )
    assert HighlightsService().search_highlights(index, ["alpha beta"])[0] == []


def test_phrase_with_adjacent_words_is_highlighted() -> None:
    first = WordEntry(
        x0=10,
        y0=20,
        x1=30,
        y1=25,
        original="alpha",
        normalized="alpha",
        block_no=0,
        line_no=0,
        word_no=0,
    )
    second = WordEntry(
        x0=35,
        y0=20,
        x1=55,
        y1=25,
        original="beta",
        normalized="beta",
        block_no=0,
        line_no=0,
        word_no=1,
    )
    index = WordIndex(
        by_normalized={"alpha": [first], "beta": [second]},
        by_line={(0, 0): [first, second]},
        page_width=100.0,
        page_height=200.0,
        rotation=0,
    )
    highlights, _, _ = HighlightsService().search_highlights(index, ["alpha beta"])
    assert len(highlights) == 1
    assert highlights[0].w == pytest.approx(45.0 / 100.0)


def test_rotation_applies_to_combined_phrase_bbox() -> None:
    first = WordEntry(
        x0=10,
        y0=20,
        x1=30,
        y1=25,
        original="alpha",
        normalized="alpha",
        block_no=0,
        line_no=0,
        word_no=0,
    )
    second = WordEntry(
        x0=35,
        y0=20,
        x1=55,
        y1=25,
        original="beta",
        normalized="beta",
        block_no=0,
        line_no=0,
        word_no=1,
    )
    index = WordIndex(
        by_normalized={"alpha": [first], "beta": [second]},
        by_line={(0, 0): [first, second]},
        page_width=300.0,
        page_height=200.0,
        rotation=90,
    )
    highlights, applied, confidence = HighlightsService().search_highlights(index, ["alpha beta"])
    assert applied is True
    assert confidence == "rotation"
    assert len(highlights) == 1
    assert highlights[0].x == pytest.approx(275.0 / 300.0)
    assert highlights[0].y == pytest.approx(10.0 / 200.0)
    assert highlights[0].w == pytest.approx(5.0 / 300.0)
    assert highlights[0].h == pytest.approx(45.0 / 200.0)
