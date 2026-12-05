"""CTB/STB plot-style access (vendored ezdxf parser, MIT)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol


class IPlotStyleLoader(Protocol):
    def __call__(self, filename: str) -> Any: ...


class PlotStyleService:
    """Load a configured CTB/STB file and expose its ACI styles."""

    def __init__(self, loader: IPlotStyleLoader, path: str | None) -> None:
        self._loader = loader
        self._path = path

    @property
    def available(self) -> bool:
        return bool(self._path and Path(self._path).is_file())

    def load(self) -> dict[str, Any]:
        path = self._path
        if not path or not Path(path).is_file():
            return {"available": False, "styles": []}
        table = self._loader(str(path))
        styles: list[dict[str, Any]] = []
        for index, style in enumerate(table):
            color = style.color
            styles.append(
                {
                    "index": index,
                    "aci": getattr(style, "aci", index),
                    "color": list(color) if color is not None else None,
                    "lineweight": style.get_lineweight(),
                    "grayscale": bool(getattr(style, "grayscale", False)),
                    "dithering": bool(getattr(style, "dithering", False)),
                }
            )
        return {
            "available": True,
            "name": Path(path).name,
            "description": getattr(table, "description", ""),
            "styles": styles,
        }
