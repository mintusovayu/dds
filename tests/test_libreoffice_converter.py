"""LibreOffice converter and PDF preview smoke tests."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from dds_core.infrastructure.libreoffice_converter import (
    LibreOfficeConversionError,
    LibreOfficeConverter,
    find_libreoffice_binary,
)


def test_build_command_uses_writer_filter_for_docx(tmp_path: Path) -> None:
    converter = LibreOfficeConverter("/usr/bin/soffice")
    command = converter.build_command(tmp_path / "a.docx", tmp_path / "out", tmp_path / "profile")
    assert command[-1].endswith("a.docx")
    assert "pdf:writer_pdf_Export" in command
    assert any(item.startswith("-env:UserInstallation=file://") for item in command)
    assert "--headless" in command


def test_build_command_uses_calc_filter_for_xls(tmp_path: Path) -> None:
    converter = LibreOfficeConverter("/usr/bin/soffice")
    command = converter.build_command(tmp_path / "a.xls", tmp_path / "out", tmp_path / "profile")
    assert "pdf:calc_pdf_Export" in command


def test_rejects_unsupported_extension(tmp_path: Path) -> None:
    converter = LibreOfficeConverter("/usr/bin/soffice")
    with pytest.raises(LibreOfficeConversionError, match="unsupported"):
        converter.build_command(tmp_path / "a.txt", tmp_path / "out", tmp_path / "profile")


def test_find_libreoffice_binary_returns_none_for_bad_explicit(tmp_path: Path) -> None:
    assert find_libreoffice_binary(tmp_path / "missing") is None


@pytest.mark.skipif(
    shutil.which("soffice") is None and shutil.which("libreoffice") is None,
    reason="LibreOffice is not installed",
)
def test_convert_docx_to_pdf_with_real_libreoffice(tmp_path: Path) -> None:
    from docx import Document

    source = tmp_path / "input.docx"
    document = Document()
    document.add_paragraph("Smoke conversion")
    document.save(source)
    binary = find_libreoffice_binary()
    assert binary is not None
    result = __import__("asyncio").run(
        LibreOfficeConverter(binary).convert(source, tmp_path / "work", timeout=60)
    )
    assert result.is_file()
    assert result.read_bytes()[:5] == b"%PDF-"
