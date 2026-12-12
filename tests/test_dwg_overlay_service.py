from pathlib import Path

import pymupdf
from dds_core.application.dwg.overlay_service import check_overlay


def _scene() -> dict:
    return {
        "layouts": [{"name": "L", "kind": "paper"}],
        "entities": [
            {
                "layout": "L",
                "kind": "LWPOLYLINE",
                "space": "paper",
                "bbox": [0, 0, 0, 210, 297, 0],
                "geometry": {"closed": True, "points": [[0, 0], [210, 0], [210, 297], [0, 297]]},
            },
            {
                "layout": "L",
                "kind": "LINE",
                "space": "paper",
                "bbox": [10, 10, 0, 200, 287, 0],
                "geometry": {"points": [[10, 10], [200, 287]]},
            },
        ],
    }


def test_overlay_compatible_when_frame_maps_to_page(tmp_path: Path) -> None:
    pdf = tmp_path / "page.pdf"
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(0, 0, 595, 842), color=(0, 0, 0), width=1)
    page.draw_line(pymupdf.Point(28, 28), pymupdf.Point(567, 814), color=(0, 0, 0))
    document.save(pdf)
    document.close()
    result = check_overlay(_scene(), pdf, 0, "L")
    assert result.compatible is True
    assert result.crop == (0.0, 0.0, 210.0, 297.0)
    assert result.hit2 >= 0.8


def test_overlay_disabled_without_pdf_frame(tmp_path: Path) -> None:
    pdf = tmp_path / "blank.pdf"
    document = pymupdf.open()
    document.new_page(width=595, height=842)
    document.save(pdf)
    document.close()
    result = check_overlay(_scene(), pdf, 0, "L")
    assert result.compatible is False
    assert result.crop is None




def test_overlay_frame_mode_for_inset_pdf_page(tmp_path: Path) -> None:
    scene = _scene()
    scene["entities"][0]["bbox"] = [0, 0, 0, 420, 297, 0]
    scene["entities"][0]["geometry"]["points"] = [[0, 0], [420, 0], [420, 297], [0, 297]]
    scene["entities"][1]["bbox"] = [20, 20, 0, 400, 277, 0]
    scene["entities"][1]["geometry"]["points"] = [[20, 20], [400, 277]]
    pdf = tmp_path / "inset.pdf"
    document = pymupdf.open()
    page = document.new_page(width=841, height=595)
    page.draw_rect(pymupdf.Rect(2.5, 2.5, 838.5, 592.5), color=(0, 0, 0), width=1)
    page.draw_line(pymupdf.Point(40, 40), pymupdf.Point(800, 550), color=(0, 0, 0))
    document.save(pdf)
    document.close()
    result = check_overlay(scene, pdf, 0, "L")
    assert result.compatible is True
    assert result.mode == "frame"
    assert result.page_rect is not None
    assert result.page_rect[2] > result.crop[2]


def test_page_mode_returns_page_rect_equal_to_crop(tmp_path: Path) -> None:
    pdf = tmp_path / "page-mode.pdf"
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(0, 0, 595, 842), color=(0, 0, 0), width=1)
    page.draw_line(pymupdf.Point(28, 28), pymupdf.Point(567, 814), color=(0, 0, 0))
    document.save(pdf)
    document.close()
    result = check_overlay(_scene(), pdf, 0, "L")
    assert result.mode == "page"
    assert result.page_rect == result.crop


def test_auto_layout_is_resolved_to_paper_layout(tmp_path: Path) -> None:
    pdf = tmp_path / "auto.pdf"
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(0, 0, 595, 842), color=(0, 0, 0), width=1)
    page.draw_line(pymupdf.Point(28, 28), pymupdf.Point(567, 814), color=(0, 0, 0))
    document.save(pdf)
    document.close()
    result = check_overlay(_scene(), pdf, 0, "auto")
    assert result.layout == "L"
    assert result.compatible is True


def test_overlay_ignores_expanded_block_outliers(tmp_path: Path) -> None:
    scene = _scene()
    scene["extents"] = [-10, -10, 0, 220, 307, 0]
    scene["entities"].append({
        "layout": "L",
        "kind": "LWPOLYLINE",
        "space": "paper",
        "bbox": [-189000, 280000, 0, -188000, 281000, 0],
        "geometry": {
            "closed": True,
            "points": [[-189000, 280000], [-188000, 280000],
                       [-188000, 281000], [-189000, 281000]],
        },
    })
    pdf = tmp_path / "page.pdf"
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(0, 0, 595, 842), color=(0, 0, 0), width=1)
    page.draw_line(pymupdf.Point(28, 28), pymupdf.Point(567, 814), color=(0, 0, 0))
    document.save(pdf)
    document.close()
    result = check_overlay(scene, pdf, 0, "L")
    assert result.compatible is True
    assert result.crop is not None
    assert result.crop[0] >= -10
    assert result.crop[3] <= 307


def test_overlay_rejects_implausibly_large_frame(tmp_path: Path) -> None:
    scene = _scene()
    scene.pop("extents", None)
    scene["entities"][0]["bbox"] = [-189000, -8000, 0, -169000, -6000, 0]
    scene["entities"][0]["geometry"]["points"] = [
        [-189000, -8000], [-169000, -8000], [-169000, -6000], [-189000, -6000]
    ]
    pdf = tmp_path / "page.pdf"
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(0, 0, 595, 842), color=(0, 0, 0), width=1)
    document.save(pdf)
    document.close()
    result = check_overlay(scene, pdf, 0, "L")
    assert result.compatible is False
    assert result.crop is None
