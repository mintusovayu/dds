"""SHX/SHP stroke-font parser (ported from CADCraft/acadrust).

The binary container and pen program follow the public shape-description
format. Glyphs are returned as flattened polylines in font units.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_TAU = math.tau
_PI_8 = math.pi / 8.0
_MAX_FONT_BYTES = 32 * 1024 * 1024
_MAX_FONT_DEPTH = 16
_MAX_CACHED_FONTS = 64


def _disp(value: int) -> int:
    """Signed displacement byte (CAD shape command 8/9)."""
    return value - 256 if value >= 128 else value


@dataclass
class _Shape:
    codes: list[int] = field(default_factory=list)


@dataclass
class ShxFontReader:
    """Load a compiled SHX font and expose glyphs as polylines."""

    directory: str | Path

    def __post_init__(self) -> None:
        self._directory = Path(self.directory)
        self._fonts: dict[str, _Font] = {}
        self._lock = threading.Lock()

    def available(self) -> list[str]:
        if not self._directory.is_dir():
            return []
        return sorted(
            path.name
            for path in self._directory.iterdir()
            if path.suffix.lower() in {".shx", ".shp"}
        )

    def load(self, name: str) -> _Font:
        with self._lock:
            cached = self._fonts.get(name)
            if cached is not None:
                return cached
        if not name or Path(name).name != name or "\\" in name:
            raise ValueError("invalid SHX font name")
        path = (self._directory / name).resolve()
        if not path.is_relative_to(self._directory.resolve()) or not path.is_file():
            raise FileNotFoundError(path)
        if path.stat().st_size > _MAX_FONT_BYTES:
            raise ValueError("SHX font exceeds size limit")
        font = _Font.parse(path.read_bytes())
        with self._lock:
            self._fonts[name] = font
            if len(self._fonts) > _MAX_CACHED_FONTS:
                self._fonts.pop(next(iter(self._fonts)))
        return font

    def text_path(self, name: str, text: str, height: float = 1.0) -> dict[str, Any]:
        font = self.load(name)
        paths, flat = font.text_path(text, height)
        return {
            "font": name,
            "height": height,
            "stroke": "STROKE",
            "paths": paths,
            "points": flat,
        }


class _Font:
    def __init__(self, shapes: dict[int, _Shape], above: float) -> None:
        self.shapes = shapes
        self.above = above if above > 0 else 1.0

    @classmethod
    def parse(cls, data: bytes) -> _Font:
        end = data.find(b"\x1a")
        if end < 0:
            raise ValueError("not an SHX font")
        rest = data[end + 1 :]
        if len(rest) < 2:
            raise ValueError("truncated SHX font")
        count = int.from_bytes(rest[:2], "little")
        offset = 2
        shapes: dict[int, _Shape] = {}
        for _ in range(count):
            if offset + 4 > len(rest):
                raise ValueError("truncated SHX shape table")
            number = int.from_bytes(rest[offset : offset + 2], "little")
            length = int.from_bytes(rest[offset + 2 : offset + 4], "little")
            offset += 4
            record = rest[offset : offset + length]
            offset += length
            name_end = record.find(0)
            if name_end < 0:
                name_end = len(record)
            codes = list(record[name_end + 1 :])
            shapes[number] = _Shape(codes)
        above = 32.0
        if 0 in shapes and shapes[0].codes:
            above = float(max(1, shapes[0].codes[0]))
        return cls(shapes, above)

    def text_path(self, text: str, height: float) -> tuple[list[list[list[float]]], list[list[float]]]:
        pen_x = 0.0
        raw: list[list[list[float]]] = []
        for char in text:
            shapes = self._glyph(char)
            strokes, advance = self._interpret(shapes)
            for stroke in strokes:
                raw.append([[pen_x + x, y] for x, y in stroke])
            pen_x += advance
        if not raw:
            return [], []
        top = max(abs(point[1]) for path in raw for point in path)
        scale = height / top if top > 0 and height > 0 else 1.0
        paths = [[[point[0] * scale, point[1] * scale] for point in path] for path in raw]
        flat = [point for path in paths for point in path]
        return paths, flat

    def _glyph(self, char: str) -> list[int]:
        candidates = [ord(char)]
        try:
            candidates.append(char.encode("cp1251")[0])
        except (UnicodeEncodeError, LookupError):
            pass
        for number in candidates:
            shape = self.shapes.get(number)
            if shape is not None and shape.codes:
                return shape.codes
        fallback = self.shapes.get(ord("?"))
        return fallback.codes if fallback is not None else []

    def _interpret(
        self, codes: list[int], depth: int = 0
    ) -> tuple[list[list[tuple[float, float]]], float]:
        pen = [0.0, 0.0, False, 1.0]
        stack: list[tuple[float, float]] = []
        strokes: list[list[tuple[float, float]]] = []
        current: list[tuple[float, float]] = []
        index = 0
        if depth > _MAX_FONT_DEPTH:
            return [], 0.0

        def next_code() -> int:
            nonlocal index
            value = codes[index] if index < len(codes) else 0
            index += 1
            return value

        def skip_command() -> None:
            nonlocal index
            if index >= len(codes):
                return
            command = codes[index]
            index += 1
            extra = 1 if command in (3, 4, 7) else (2 if command in (8, 10) else 0)
            if command == 9:
                while index + 1 < len(codes):
                    dx = codes[index]
                    dy = codes[index + 1]
                    index += 2
                    if dx == 0 and dy == 0:
                        break
            index += extra

        def finish() -> None:
            nonlocal current
            if len(current) >= 2:
                strokes.append(current)
            current = []

        def move(dx: float, dy: float) -> None:
            start = (pen[0], pen[1])
            pen[0] += dx
            pen[1] += dy
            if pen[2]:
                if not current:
                    current.append(start)
                current.append((pen[0], pen[1]))

        while index < len(codes):
            code = codes[index]
            index += 1
            if code == 0:
                break
            if code == 1:
                pen[2] = True
            elif code == 2:
                pen[2] = False
                finish()
            elif code == 3:
                divisor = next_code()
                if divisor:
                    pen[3] /= divisor
            elif code == 4:
                pen[3] *= next_code()
            elif code == 5:
                stack.append((pen[0], pen[1]))
            elif code == 6:
                if stack:
                    finish()
                    pen[0], pen[1] = stack.pop()
            elif code == 7:
                number = next_code()
                nested, _ = (
                    self._interpret(self.shapes[number].codes, depth + 1)
                    if number in self.shapes
                    else ([], 0)
                )
                for chain in nested:
                    strokes.append(
                        [(pen[0] + x * pen[3], pen[1] + y * pen[3]) for x, y in chain]
                    )
            elif code == 8:
                move(_disp(next_code()) * pen[3], _disp(next_code()) * pen[3])
            elif code == 9:
                while True:
                    dx = _disp(next_code())
                    dy = _disp(next_code())
                    if dx == 0 and dy == 0:
                        break
                    move(dx * pen[3], dy * pen[3])
            elif code == 10:
                radius = next_code() * pen[3]
                spec = next_code()
                clockwise = spec < 0
                spec = abs(spec)
                start = (spec & 0x0F) * _PI_8
                span = ((spec >> 4) & 0x0F) or 8
                sweep = span * _PI_8 * (-1 if clockwise else 1)
                ox, oy = pen[0], pen[1]
                for step in range(1, int(max(span, 1.0) * 2) + 1):
                    angle = start + sweep * step / (max(span, 1.0) * 2)
                    move(
                        ox + radius * (math.cos(angle) - math.cos(start)) - pen[0],
                        oy + radius * (math.sin(angle) - math.sin(start)) - pen[1],
                    )
            elif code == 14:
                skip_command()
            elif code >= 16:
                length = (code >> 4) * pen[3]
                angle = (code & 0x0F) * _PI_8
                move(length * math.cos(angle), length * math.sin(angle))
        finish()
        return strokes, pen[0]
