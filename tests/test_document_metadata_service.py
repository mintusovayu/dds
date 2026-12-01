"""Тесты DocumentMetadataService."""

from __future__ import annotations

from dds_core.application.document_metadata_service import DocumentMetadataService
from dds_core.application.file_name_parser import ParsedFileName


class _RefRepo:
    def __init__(self, codes, aliases=None):
        self.codes = set(codes)
        self.aliases = aliases or {}

    def get_codes(self):
        return set(self.codes)

    def resolve_alias(self, value):
        return self.aliases.get(value)


class _DocRepo:
    def __init__(self, rows, pending=False):
        self.rows = rows
        self.pending = pending
        self.updates = []

    def has_pending_documents(self):
        return self.pending

    def documents(self):
        return self.rows

    def update_metadata(self, updates):
        self.updates.extend(updates)


def _service(rows, parser):
    return DocumentMetadataService(
        repository=_DocRepo(rows, pending=True),
        object_repo=_RefRepo({"O"}),
        discipline_repo=_RefRepo({"D"}),
        document_type_repo=_RefRepo({"T"}),
        parser=parser,
    )


def test_has_pending_and_valid_update() -> None:
    service = _service(
        [("d1", "a-O-D-T-r.pdf")],
        lambda _path: ParsedFileName("O", "D", "T", True),
    )
    assert service.has_pending_documents() is True
    assert service.update_all_documents() == 1
    assert service._repository.updates == [("d1", "O", "D", "T", 0)]


def test_invalid_name_marks_unmatched() -> None:
    service = _service(
        [("d1", "bad.pdf")],
        lambda _path: ParsedFileName(is_valid=False),
    )
    service.update_all_documents()
    assert service._repository.updates == [("d1", None, None, None, 1)]


def test_alias_resolution() -> None:
    service = DocumentMetadataService(
        repository=_DocRepo([]),
        object_repo=_RefRepo(set(), {"obj": "O"}),
        discipline_repo=_RefRepo({"D"}),
        document_type_repo=_RefRepo({"T"}),
    )
    resolved = service._resolve_code("obj", service._object_repo)
    assert resolved.code == "O"
    assert resolved.is_matched is True


def test_empty_code_is_unmatched() -> None:
    service = _service([], lambda _path: ParsedFileName())
    resolved = service._resolve_code(None, service._object_repo)
    assert resolved.code is None
    assert resolved.is_matched is False


def test_new_wbs_code_is_registered_during_metadata_update() -> None:
    class _RegisteringRepo(_RefRepo):
        def __init__(self):
            super().__init__(set())
            self.added = []

        def add_code(self, code, description=""):
            self.added.append((code, description))
            self.codes.add(code)

    repo = _RegisteringRepo()
    service = DocumentMetadataService(
        repository=_DocRepo([]),
        object_repo=repo,
        discipline_repo=_RefRepo({"D"}),
        document_type_repo=_RefRepo({"T"}),
    )
    resolved = service._resolve_code(
        "9999", repo, auto_register_object=True
    )
    assert resolved.code == "9999"
    assert resolved.is_matched is True
    assert repo.added == [("9999", "")]
