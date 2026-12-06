"""Service-level TQR: layout должен заменить form-only Customer."""

from __future__ import annotations

from dds_core.application.tqr_resolution_service import TqrResolutionService


class _Repo:
    def __init__(self, existing=None):
        self.saved = None
        self.existing = existing

    def invalidate(self, doc_id):
        return None

    def load_resolution(self, doc_id):
        return self.existing

    def document(self, doc_id):
        return {"file_path": "1800-1430-214-TQR-011-C.pdf"}

    def load_registry(self):
        return {}

    def page_texts(self, doc_id):
        return (
            [
                "Customer Resolution/ Решение Заказчика\n"
                "Name /\nSignature /\nJob Title /\nDate /\n"
                "AS Resolution/ Решение АН\n"
                "Ответ АН."
            ],
            [0],
        )

    def save_resolution(self, *args):
        self.saved = args


def test_layout_overrides_form_only_customer() -> None:
    repo = _Repo()
    service = TqrResolutionService(repo)
    words = [
        (40.0, 100.0, 250.0, 110.0, "Customer Resolution/ Решение Заказчика"),
        (52.0, 120.0, 130.0, 130.0, "Accepted/ Принято"),
        (180.0, 120.0, 500.0, 130.0, "Согласовано без изменений."),
        (40.0, 300.0, 120.0, 310.0, "AS Resolution/ Решение АН"),
        (40.0, 320.0, 500.0, 330.0, "Ответ АН."),
    ]
    service._pdf_layout = lambda _path: [words]  # type: ignore[method-assign]

    result = service.ensure_tqr_resolution("doc")

    assert result["source"] == "pdf_layout"
    assert "Согласовано без изменений" in result["customer_resolution"]
    assert "Name" not in result["customer_resolution"]
    assert "Ответ АН" in result["as_resolution"]


def test_existing_form_only_resolution_is_recomputed() -> None:
    repo = _Repo(
        {
            "customer_resolution": "Name /\nSignature /\nJob Title /\nDate /",
            "as_resolution": "",
            "source": "page_text",
            "extracted_at": "",
            "confidence": 1.0,
            "pages": [0],
        }
    )
    service = TqrResolutionService(repo)
    words = [
        (40.0, 100.0, 250.0, 110.0, "Customer Resolution/ Решение Заказчика"),
        (180.0, 120.0, 500.0, 130.0, "Согласовано без изменений."),
        (40.0, 300.0, 120.0, 310.0, "AS Resolution/ Решение АН"),
        (40.0, 320.0, 500.0, 330.0, "Ответ АН."),
    ]
    service._pdf_layout = lambda _path: [words]  # type: ignore[method-assign]
    result = service.ensure_tqr_resolution("doc")
    assert "Согласовано без изменений" in result["customer_resolution"]
    assert result["source"] == "pdf_layout"


def test_precompute_all_counts_sources() -> None:
    class _Repo:
        def tqr_document_ids(self):
            return ["a", "b", "c"]

    service = TqrResolutionService(_Repo())
    results = {
        "a": {"source": "pdf_layout"},
        "b": {"source": "registry"},
        "c": {"source": "none"},
    }
    service.ensure_tqr_resolution = lambda doc_id, **_kwargs: results[doc_id]  # type: ignore[method-assign]
    counts = service.precompute_all(force=True)
    assert counts["documents"] == 3
    assert counts["updated"] == 3
    assert counts["pdf_layout"] == 1
    assert counts["registry"] == 1
    assert counts["none"] == 1


def test_card_mode_does_not_read_pdf_layout() -> None:
    class _NoPdfRepo:
        def invalidate(self, doc_id):
            return None

        def load_resolution(self, doc_id):
            return None

        def document(self, doc_id):
            return {"file_path": "1800-1430-214-TQR-011-C.pdf"}

        def load_registry(self):
            return {}

        def page_texts(self, doc_id):
            return (
                [
                    "Customer Resolution/ Решение Заказчика\n"
                    "Name /\nSignature /\nJob Title /\nDate /"
                ],
                [0],
            )

        def save_resolution(self, *args):
            return None

    service = TqrResolutionService(_NoPdfRepo())
    service._pdf_layout = lambda _path: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("PDF layout must not run in card mode")
    )
    result = service.ensure_tqr_resolution("doc", allow_layout=False)
    assert result["source"] in {"page_text", "none"}


def test_partial_registry_row_does_not_erase_extracted_fields() -> None:
    class _PartialRegistryRepo(_Repo):
        def load_registry(self):
            return {"1800-1430-214-TQR-011-C": {
                "customer_resolution": "",
                "as_resolution": "Ответ из реестра",
            }}

        def page_texts(self, doc_id):
            return (
                [
                    "Customer Resolution/ Решение Заказчика\n"
                    "Согласовано из текста.\n"
                    "AS Resolution/ Решение АН\n"
                    "Ответ из текста."
                ],
                [0],
            )

    repo = _PartialRegistryRepo()
    service = TqrResolutionService(repo)
    result = service.ensure_tqr_resolution("doc", allow_layout=False)
    assert "Согласовано из текста" in result["customer_resolution"]
    assert result["as_resolution"] == "Ответ из реестра"


def test_as_only_cached_resolution_is_not_recomputed() -> None:
    repo = _Repo({
        "customer_resolution": "",
        "as_resolution": "Ответ АН",
        "source": "registry",
        "extracted_at": "",
        "confidence": 1.0,
        "pages": [0],
    })
    service = TqrResolutionService(repo)
    service._pdf_layout = lambda _path: (_ for _ in ()).throw(  # type: ignore[method-assign]
        AssertionError("layout must not run for a valid AS-only row")
    )
    result = service.ensure_tqr_resolution("doc")
    assert result["as_resolution"] == "Ответ АН"
    assert result["source"] == "registry"
