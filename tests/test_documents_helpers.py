"""Coverage for document helpers and native-file safety."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_web.documents import build_or_get_word_index, resolve_native_file
from fastapi import HTTPException


class _Cache:
    def get_or_build(self, doc_id, page, file_hash, build):
        return build()


class _Extractor:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.closed = False

    def open_document(self, _path):
        if self.error is not None:
            raise self.error
        extractor = self

        class _Document:
            def build_word_index(self, page):
                if isinstance(extractor.result, Exception):
                    raise extractor.result
                return extractor.result

            def close(self):
                extractor.closed = True

        return _Document()


def _ctx(**kwargs):
    return SimpleNamespace(
        rd_directory=str(kwargs.pop("rd_directory", "/tmp")),
        word_index_cache=kwargs.pop("cache", _Cache()),
        text_extractor=kwargs.pop("extractor", _Extractor("index")),
        **kwargs,
    )


def test_build_word_index_success_and_close() -> None:
    extractor = _Extractor("index")
    ctx = _ctx(extractor=extractor)
    assert build_or_get_word_index(ctx, "d", 0, "h", Path("/tmp/d.pdf")) == "index"
    assert extractor.closed is True


def test_build_word_index_unavailable() -> None:
    with pytest.raises(HTTPException) as exc:
        build_or_get_word_index(_ctx(cache=None), "d", 0, "h", Path("/tmp/d.pdf"))
    assert exc.value.status_code == 503


def test_build_word_index_open_error() -> None:
    with pytest.raises(HTTPException) as exc:
        build_or_get_word_index(
            _ctx(extractor=_Extractor(error=OSError("bad"))),
            "d",
            0,
            "h",
            Path("/tmp/d.pdf"),
        )
    assert exc.value.status_code == 500


@pytest.mark.parametrize("error,status", [(IndexError("bad page"), 400), (ValueError("bad"), 500)])
def test_build_word_index_page_errors(error, status) -> None:
    extractor = _Extractor(result=error)
    with pytest.raises(HTTPException) as exc:
        build_or_get_word_index(_ctx(extractor=extractor), "d", 0, "h", Path("/tmp/d.pdf"))
    assert exc.value.status_code == status
    assert extractor.closed is True


def test_native_file_rejects_missing_repository(tmp_path: Path) -> None:
    with pytest.raises(HTTPException) as exc:
        resolve_native_file(SimpleNamespace(rd_directory=str(tmp_path)), "d")
    assert exc.value.status_code == 503


def test_native_file_rejects_traversal(tmp_path: Path) -> None:
    class _Repo:
        def for_doc(self, _doc_id):
            return ("d", "../outside.dwg")

    ctx = SimpleNamespace(rd_directory=str(tmp_path), native_file_repository=_Repo())
    with pytest.raises(HTTPException) as exc:
        resolve_native_file(ctx, "d")
    assert exc.value.status_code == 403


def test_native_file_rejects_symlink_escape(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-secret.dwg"
    outside.write_bytes(b"secret")
    link = tmp_path / "inside.dwg"
    link.symlink_to(outside)

    class _Repo:
        def for_doc(self, _doc_id):
            return ("d", "inside.dwg")

    ctx = SimpleNamespace(rd_directory=str(tmp_path), native_file_repository=_Repo())
    with pytest.raises(HTTPException) as exc:
        resolve_native_file(ctx, "d")
    assert exc.value.status_code == 403


def test_native_file_rejects_absolute_path(tmp_path: Path) -> None:
    class _Repo:
        def for_doc(self, _doc_id):
            return ("d", "/etc/passwd")

    ctx = SimpleNamespace(rd_directory=str(tmp_path), native_file_repository=_Repo())
    with pytest.raises(HTTPException) as exc:
        resolve_native_file(ctx, "d")
    assert exc.value.status_code == 403


def test_runtime_path_allows_absolute_path_inside_root(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from dds_web.document_paths import resolve_runtime_path

    root = tmp_path / "rd"
    root.mkdir()
    target = root / "doc.pdf"
    target.write_bytes(b"pdf")
    ctx = SimpleNamespace(rd_directory=str(root))
    assert resolve_runtime_path(ctx, str(target)) == target


def test_runtime_path_trusted_prefix_only_with_explicit_env(
    tmp_path: Path, monkeypatch
) -> None:
    from types import SimpleNamespace

    from dds_web.document_paths import resolve_runtime_path

    root = tmp_path / "rd"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (outside / "doc.pdf").write_bytes(b"pdf")
    (root / "3D").symlink_to(outside, target_is_directory=True)
    ctx = SimpleNamespace(rd_directory=str(root))
    monkeypatch.delenv("DDS_RD_TRUSTED_PREFIXES", raising=False)
    with pytest.raises(Exception) as exc:
        resolve_runtime_path(ctx, "3D/doc.pdf")
    assert "Недопустимый путь" in str(exc.value)
    monkeypatch.setenv("DDS_RD_TRUSTED_PREFIXES", "3D")
    resolved = resolve_runtime_path(ctx, "3D/doc.pdf")
    assert resolved.read_bytes() == b"pdf"
