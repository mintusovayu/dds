"""Единый перечень native-форматов и их приоритет."""

from __future__ import annotations

NATIVE_FILE_EXTENSIONS: tuple[str, ...] = (
    ".dwg",
    ".dxf",
    ".xls",
    ".xlsx",
    ".xlsm",
    ".doc",
    ".docx",
    ".rtf",
    ".odt",
    ".ods",
    ".odp",
    ".ppt",
    ".pptx",
    ".vsd",
    ".vsdx",
    ".mpp",
    ".zip",
    ".7z",
    ".rar",
)

NATIVE_EXTENSION_PRIORITY: dict[str, int] = {
    ".dwg": 100,
    ".dxf": 95,
    ".zip": 90,
    ".7z": 89,
    ".rar": 88,
    ".xlsx": 80,
    ".xlsm": 78,
    ".xls": 75,
    ".docx": 70,
    ".doc": 65,
    ".odt": 60,
    ".ods": 60,
    ".odp": 60,
    ".pptx": 55,
    ".ppt": 50,
    ".rtf": 45,
    ".vsdx": 40,
    ".vsd": 35,
    ".mpp": 30,
}
