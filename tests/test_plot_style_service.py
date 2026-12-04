"""CTB/STB plot-style service."""

from __future__ import annotations

from pathlib import Path

from dds_core.application.plot_style_service import PlotStyleService
from dds_core.infrastructure import acadctb


def test_service_reads_configured_ctb(tmp_path: Path) -> None:
    table = acadctb.new_ctb()
    table[1].color = (10, 20, 30)
    table[1].set_lineweight(0.35)
    path = tmp_path / "plot.ctb"
    table.save(str(path))
    service = PlotStyleService(acadctb.load, str(path))
    payload = service.load()
    assert payload["available"] is True
    style = next(item for item in payload["styles"] if item["aci"] == 1)
    assert style["color"] == [10, 20, 30]
    assert abs(style["lineweight"] - 0.35) < 1e-6


def test_service_without_file() -> None:
    assert PlotStyleService(acadctb.load, None).load()["available"] is False
