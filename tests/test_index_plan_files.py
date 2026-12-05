"""Матрица тестов построения плана индексации для разных файлов.

Проверяет поведение ``build_index_plan`` и
``build_index_plan_in_subprocess`` на реальных PDF, созданных
PyMuPDF, без запуска полного конвейера и без боевой БД:

+--------------------------+----------------------------------------+
| Класс файла              | Ожидание                               |
+==========================+========================================+
| валидный PDF             | план, страницы с текстом               |
| пустой файл (0 байт)     | ``None`` (ошибка, без исключения)      |
| мусор с расширением .pdf | ``None``                               |
| обрезанный PDF           | не падает; план либо ``None``, либо    |
|                          | согласованный                          |
| PDF с паролем            | ``None``                               |
| страница без текста      | план есть, ``pages`` пуст (skip empty) |
| много страниц (120)      | ``page_count == 120``                  |
| большой формат страницы  | план есть, текст извлечён              |
+--------------------------+----------------------------------------+

Тесты не зависят от ``ProcessTaskRunner``: subprocess-worker
вызывается напрямую (picklable-функция), что проверяет его
контракт без накладных расходов на fork.
"""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
import pytest
from dds_core.application.index_plan_builder import (
    build_index_plan,
    build_index_plan_result,
)
from dds_core.domain import config as core_config
from dds_core.domain.models import ScanErrorCode
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor
from dds_core.subprocess_tasks.pdf_workers import build_index_plan_in_subprocess


@pytest.fixture(scope="module")
def extractor() -> PyMuPDFTextExtractor:
    """Экстрактор PyMuPDF для тестов."""
    return PyMuPDFTextExtractor()


def _make_pdf(path: Path, pages: int = 1, width: float = 595, height: float = 842) -> None:
    """Создаёт PDF с текстом на каждой странице."""
    doc = fitz.open()
    for index in range(pages):
        page = doc.new_page(width=width, height=height)
        page.insert_text((72, 72), f"hydraulic pump page {index}")
    doc.save(str(path))
    doc.close()


def _plan_for(path: Path, extractor: PyMuPDFTextExtractor):
    """Строит план для файла (как это делает worker)."""
    stat = path.stat()
    return build_index_plan(
        doc_id="doc-1",
        file_path=path.name,
        file_hash="hash",
        file_size=stat.st_size,
        last_modified="2026-01-01T00:00:00+00:00",
        abs_file_path=str(path),
        text_extractor=extractor,
    )


def test_valid_pdf_builds_plan(tmp_path: Path, extractor: PyMuPDFTextExtractor) -> None:
    """Валидный PDF: план и текст страницы."""
    path = tmp_path / "valid.pdf"
    _make_pdf(path)

    plan = _plan_for(path, extractor)

    assert plan is not None
    assert plan.page_count == 1
    assert len(plan.pages) == 1
    assert "hydraulic" in plan.pages[0].text


def test_empty_file_returns_none(tmp_path: Path, extractor: PyMuPDFTextExtractor) -> None:
    """Пустой файл: worker возвращает ``None`` без исключения."""
    path = tmp_path / "empty.pdf"
    path.write_bytes(b"")

    assert _plan_for(path, extractor) is None


def test_garbage_file_returns_none(tmp_path: Path, extractor: PyMuPDFTextExtractor) -> None:
    """Мусор с расширением .pdf: ``None`` без исключения."""
    path = tmp_path / "garbage.pdf"
    path.write_bytes(b"this is not a pdf at all")

    assert _plan_for(path, extractor) is None


def test_truncated_pdf_does_not_crash(tmp_path: Path, extractor: PyMuPDFTextExtractor) -> None:
    """Обрезанный PDF: либо ``None``, либо согласованный план."""
    source = tmp_path / "source.pdf"
    _make_pdf(source, pages=3)
    data = source.read_bytes()
    truncated = tmp_path / "truncated.pdf"
    truncated.write_bytes(data[: max(1, len(data) // 2)])

    plan = _plan_for(truncated, extractor)

    if plan is not None:
        assert plan.page_count >= 1
        assert len(plan.pages) <= plan.page_count


def test_encrypted_pdf_returns_none(tmp_path: Path, extractor: PyMuPDFTextExtractor) -> None:
    """PDF с паролем: ``None`` без исключения."""
    path = tmp_path / "encrypted.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "secret")
    doc.save(
        str(path),
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    doc.close()

    plan = _plan_for(path, extractor)
    # Без пароля текст недоступен: допустим ``None`` или пустой план.
    assert plan is None or plan.pages == ()


def test_image_only_page_has_no_text_pages(
    tmp_path: Path,
    extractor: PyMuPDFTextExtractor,
) -> None:
    """Страница без текстового слоя: план есть, ``pages`` пуст."""
    path = tmp_path / "image-only.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.draw_rect(fitz.Rect(10, 10, 200, 200), color=(1, 0, 0))
    doc.save(str(path))
    doc.close()

    plan = _plan_for(path, extractor)

    assert plan is not None
    assert plan.page_count == 1
    assert plan.pages == ()


def test_many_pages(tmp_path: Path, extractor: PyMuPDFTextExtractor) -> None:
    """Многостраничный документ индексируется полностью."""
    path = tmp_path / "many-pages.pdf"
    _make_pdf(path, pages=120)

    plan = _plan_for(path, extractor)

    assert plan is not None
    assert plan.page_count == 120
    assert len(plan.pages) == 120


def test_large_page_format(tmp_path: Path, extractor: PyMuPDFTextExtractor) -> None:
    """Большой формат страницы не мешает извлечению текста."""
    path = tmp_path / "a0.pdf"
    _make_pdf(path, pages=1, width=2384, height=3370)

    plan = _plan_for(path, extractor)

    assert plan is not None
    assert plan.page_count == 1
    assert "hydraulic" in plan.pages[0].text


def test_subprocess_worker_valid_and_garbage(tmp_path: Path) -> None:
    """Subprocess-worker: валидный PDF → план, мусор → ``None``."""
    valid = tmp_path / "valid.pdf"
    _make_pdf(valid)
    garbage = tmp_path / "garbage.pdf"
    garbage.write_bytes(b"not a pdf")

    def _worker(path: Path):
        stat = path.stat()
        return build_index_plan_in_subprocess(
            doc_id="doc-1",
            file_path=path.name,
            file_hash="hash",
            file_size=stat.st_size,
            last_modified="2026-01-01T00:00:00+00:00",
            abs_file_path=str(path),
        )

    valid_result = _worker(valid)
    assert valid_result.plan is not None

    garbage_result = _worker(garbage)
    assert garbage_result.plan is None
    assert garbage_result.error_code == ScanErrorCode.CORRUPT


def test_result_classifies_empty_corrupt_encrypted(
    tmp_path: Path,
    extractor: PyMuPDFTextExtractor,
) -> None:
    """``build_index_plan_result`` различает пустой/битый/зашифрованный."""
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    garbage = tmp_path / "garbage.pdf"
    garbage.write_bytes(b"not a pdf")

    encrypted = tmp_path / "encrypted.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "secret")
    doc.save(
        str(encrypted),
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="owner",
        user_pw="user",
    )
    doc.close()

    def _result(path: Path):
        stat = path.stat()
        return build_index_plan_result(
            doc_id="doc-1",
            file_path=path.name,
            file_hash="hash",
            file_size=stat.st_size,
            last_modified="2026-01-01T00:00:00+00:00",
            abs_file_path=str(path),
            text_extractor=extractor,
        )

    assert _result(empty).error_code == ScanErrorCode.EMPTY_FILE
    assert _result(garbage).error_code == ScanErrorCode.CORRUPT
    assert _result(encrypted).error_code == ScanErrorCode.ENCRYPTED


def _result_for(path: Path, extractor: PyMuPDFTextExtractor):
    """Строит ``IndexPlanResult`` для файла."""
    stat = path.stat()
    return build_index_plan_result(
        doc_id="doc-1",
        file_path=path.name,
        file_hash="hash",
        file_size=stat.st_size,
        last_modified="2026-01-01T00:00:00+00:00",
        abs_file_path=str(path),
        text_extractor=extractor,
    )


def test_too_big_by_size(tmp_path: Path, extractor: PyMuPDFTextExtractor) -> None:
    """Файл больше лимита классифицируется как ``TOO_BIG`` без открытия."""
    path = tmp_path / "huge.pdf"
    with open(path, "wb") as handle:
        handle.truncate(core_config.MAX_DOCUMENT_SIZE_MB * 1024 * 1024 + 1)

    assert _result_for(path, extractor).error_code == ScanErrorCode.TOO_BIG


def test_too_big_by_pages(
    tmp_path: Path,
    extractor: PyMuPDFTextExtractor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Документ с числом страниц больше лимита → ``TOO_BIG``."""
    monkeypatch.setattr(core_config, "MAX_DOCUMENT_PAGES", 5)
    path = tmp_path / "many.pdf"
    doc = fitz.open()
    for _ in range(6):
        doc.new_page()
    doc.save(str(path))
    doc.close()

    assert _result_for(path, extractor).error_code == ScanErrorCode.TOO_BIG


class _FlakyDocument:
    """Документ, у которого одна страница падает."""

    def __init__(self, total: int = 3, bad_page: int = 1) -> None:
        self._total = total
        self._bad_page = bad_page
        self.closed = False

    def page_count(self) -> int:
        return self._total

    def is_encrypted(self) -> bool:
        return False

    def get_page_text(self, page_index: int) -> str:
        if page_index == self._bad_page:
            raise RuntimeError("bad page")
        return f"page {page_index}"

    def close(self) -> None:
        self.closed = True


class _FakeExtractor:
    """Экстрактор, возвращающий заданный документ."""

    def __init__(self, document: _FlakyDocument) -> None:
        self._document = document

    def open_document(self, file_path: str) -> _FlakyDocument:
        return self._document


def test_bad_page_does_not_drop_document(tmp_path: Path) -> None:
    """Ошибка одной страницы не отменяет извлечение остальных."""
    document = _FlakyDocument(total=3, bad_page=1)
    path = tmp_path / "flaky.pdf"
    path.write_bytes(b"%PDF-1.4 fake")

    result = build_index_plan_result(
        doc_id="doc-1",
        file_path="flaky.pdf",
        file_hash="hash",
        file_size=path.stat().st_size,
        last_modified="2026-01-01T00:00:00+00:00",
        abs_file_path=str(path),
        text_extractor=_FakeExtractor(document),
    )

    assert result.plan is not None
    assert [page.page_number for page in result.plan.pages] == [0, 2]
    assert document.closed is True


def test_all_pages_bad_returns_error(tmp_path: Path) -> None:
    """Если упали все страницы — документ непрочитан."""
    document = _FlakyDocument(total=2, bad_page=0)

    # Делаем все страницы сбойными.
    def _bad_page(_index: int) -> str:
        raise RuntimeError("bad page")

    document.get_page_text = _bad_page  # type: ignore[method-assign]
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"%PDF-1.4 fake")

    result = build_index_plan_result(
        doc_id="doc-1",
        file_path="bad.pdf",
        file_hash="hash",
        file_size=path.stat().st_size,
        last_modified="2026-01-01T00:00:00+00:00",
        abs_file_path=str(path),
        text_extractor=_FakeExtractor(document),
    )

    assert result.plan is None
    assert result.error_code == ScanErrorCode.INDEX_PLAN_ERROR


class _FlakyOpenExtractor:
    """Экстрактор с одной транзиентной ошибкой открытия."""

    def __init__(self, document: _FlakyDocument) -> None:
        self._document = document
        self.calls = 0

    def open_document(self, file_path: str) -> _FlakyDocument:
        self.calls += 1
        if self.calls == 1:
            raise OSError("transient I/O error")
        return self._document


def test_transient_io_error_is_retried(tmp_path: Path) -> None:
    """Однократная OSError при открытии повторяется."""
    document = _FlakyDocument(total=1, bad_page=-1)
    extractor = _FlakyOpenExtractor(document)
    path = tmp_path / "retry.pdf"
    path.write_bytes(b"%PDF-1.4 fake")

    result = build_index_plan_result(
        doc_id="doc-1",
        file_path="retry.pdf",
        file_hash="hash",
        file_size=path.stat().st_size,
        last_modified="2026-01-01T00:00:00+00:00",
        abs_file_path=str(path),
        text_extractor=extractor,
    )

    assert result.plan is not None
    assert extractor.calls == 2
