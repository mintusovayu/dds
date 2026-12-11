"""Сервис восстановления связей PDF ↔ редактируемая копия."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import PureWindowsPath
from typing import Any

from ...domain import config as core_config
from ...domain.dwg_pdf_matching import (
    DwgPdfMatch,
    MatchPolicy,
    match_dwg_to_pdf,
    parse_profile,
)
from ...domain.maintenance import (
    IDwgPdfLinkRepository,
    IEditableFileRepository,
    INativeFileRepository,
)
from ...domain.repositories import IDocumentRepository
from ...domain.scanning import IScanner
from ..editable_matcher import EditableMatch, match_editable_candidates, match_editable_files


class EditableFileService:
    """Сканирует native-файлы и сохраняет лучшую связь для каждого PDF."""

    def __init__(
        self,
        scanner: IScanner,
        document_repository: IDocumentRepository,
        native_repository: INativeFileRepository,
        rd_directory: str,
        dwg_pdf_link_repository: IDwgPdfLinkRepository | None = None,
        dwg_pdf_policy: str = core_config.DWG_PDF_MATCH_POLICY_DEFAULT,
        editable_repository: IEditableFileRepository | None = None,
    ) -> None:
        if dwg_pdf_policy not in {"legacy", "shadow", "v1"}:
            raise ValueError("dwg_pdf_policy должен быть legacy, shadow или v1")
        if dwg_pdf_policy in {"shadow", "v1"} and dwg_pdf_link_repository is None:
            raise ValueError(f"{dwg_pdf_policy} требует dwg_pdf_link_repository")
        self._scanner = scanner
        self._document_repository = document_repository
        self._native_repository = native_repository
        self._rd_directory = rd_directory
        self._dwg_pdf_link_repository = dwg_pdf_link_repository
        self._dwg_pdf_policy = dwg_pdf_policy
        self._editable_repository = editable_repository
        self._lock = threading.Lock()

    def rebuild(self, on_progress: Callable[[int, int], None] | None = None) -> dict[str, int]:
        """Пересобирает связи по текущему каталогу РД."""
        with self._lock:
            return self._rebuild_locked(on_progress)

    def _rebuild_locked(
        self, on_progress: Callable[[int, int], None] | None = None
    ) -> dict[str, int]:
        if not os.path.isdir(self._rd_directory):
            return {"native": 0, "matched": 0, "skipped": 1}

        native_abs = self._scanner.scan_native_files(self._rd_directory)
        native_rel = [
            self._scanner.get_relative_path(path, self._rd_directory) for path in native_abs
        ]
        documents = self._document_repository.load_all()
        if self._dwg_pdf_policy in {"shadow", "v1"}:
            return self._rebuild_with_audit(
                native_rel,
                documents,
                on_progress,
                use_v1_native=self._dwg_pdf_policy == "v1",
            )
        candidates = match_editable_candidates(
            {path: meta.doc_id for path, meta in documents.items()},
            native_rel,
        )
        links = self._primary_candidates(candidates)
        now = datetime.now(UTC).isoformat()
        rows: list[tuple] = []
        total_links = len(links)
        for index, link in enumerate(links, 1):
            try:
                size = os.path.getsize(os.path.join(self._rd_directory, link.file_path))
            except OSError:
                size = 0
            rows.append(
                (
                    link.doc_id,
                    link.file_path,
                    link.extension,
                    size,
                    link.match_kind,
                    link.confidence,
                    now,
                )
            )
            if on_progress is not None:
                on_progress(index, total_links)
        if self._editable_repository is not None:
            # document_editable_files is the canonical source; DB triggers
            # maintain the one-primary native read model.
            self._write_editable_candidates(candidates)
        else:
            self._native_repository.replace_all(rows)
        return {"native": len(native_rel), "matched": len(rows), "skipped": 0}

    def _rebuild_with_audit(
        self,
        native_rel: list[str],
        documents: Mapping[str, Any],
        on_progress: Callable[[int, int], None] | None,
        *,
        use_v1_native: bool,
    ) -> dict[str, int]:
        """shadow/v1: audit-карта; native-таблица по выбранной политике."""
        if self._dwg_pdf_link_repository is None:
            raise RuntimeError("dwg_pdf_link_repository не задан")
        dwg_paths = sorted(path for path in native_rel if path.lower().endswith(".dwg"))
        # Audit должен видеть все PDF на диске, а не только проиндексированные:
        # иначе DWG у неиндексированной PDF ошибочно попадает в unmatched.
        pdf_abs = self._scanner.scan_directory(self._rd_directory)
        pdf_rel = [self._scanner.get_relative_path(path, self._rd_directory) for path in pdf_abs]
        pdf_paths = sorted(path for path in pdf_rel if path.lower().endswith(".pdf"))
        matches = match_dwg_to_pdf(dwg_paths, pdf_paths, MatchPolicy())
        now = datetime.now(UTC).isoformat()
        link_rows: list[tuple] = []
        for match in matches:
            link_rows.append(
                (
                    match.dwg_path,
                    match.pdf_path,
                    match.method.value,
                    match.confidence,
                    match.variant,
                    match.candidate_count,
                    int(match.ambiguous),
                    self._dwg_pdf_policy,
                    now,
                )
            )
        self._dwg_pdf_link_repository.replace_all(link_rows)

        if not use_v1_native:
            # shadow: audit уже записан, UI-таблица остаётся legacy.
            legacy_links = match_editable_files(
                {path: meta.doc_id for path, meta in documents.items()},
                native_rel,
            )
            legacy_rows: list[tuple] = []
            for link in legacy_links:
                try:
                    size = os.path.getsize(os.path.join(self._rd_directory, link.file_path))
                except OSError:
                    size = 0
                legacy_rows.append(
                    (
                        link.doc_id,
                        link.file_path,
                        link.extension,
                        size,
                        link.match_kind,
                        link.confidence,
                        now,
                    )
                )
            if self._editable_repository is not None:
                self._write_editable(legacy_rows)
            else:
                self._native_repository.replace_all(legacy_rows)
            if on_progress is not None:
                on_progress(len(matches), len(matches))
            return {
                "native": len(native_rel),
                "matched": len(legacy_rows),
                "audit": len(matches),
                "audit_unmatched": sum(1 for match in matches if not match.pdf_path),
                "skipped": 0,
            }

        # Для UI v1 храним одного native-представителя на PDF.
        by_pdf: dict[str, list[DwgPdfMatch]] = {}
        for match in matches:
            if match.pdf_path:
                by_pdf.setdefault(match.pdf_path, []).append(match)
        selected: list[tuple] = []
        used_native: set[str] = set()
        selected_doc_ids: set[str] = set()
        for pdf_path in sorted(by_pdf):
            candidates = by_pdf[pdf_path]
            chosen = self._choose_native(pdf_path, candidates)
            if chosen is None or chosen.dwg_path in used_native:
                continue
            used_native.add(chosen.dwg_path)
            doc = documents.get(pdf_path)
            doc_id = getattr(doc, "doc_id", None)
            if not doc_id:
                continue
            selected_doc_ids.add(doc_id)
            try:
                size = os.path.getsize(os.path.join(self._rd_directory, chosen.dwg_path))
            except OSError:
                size = 0
            selected.append(
                (
                    doc_id,
                    chosen.dwg_path,
                    ".dwg",
                    size,
                    chosen.method.value,
                    chosen.confidence,
                    now,
                )
            )

        # v1 native UI: DWG имеет приоритет, но ZIP/office тоже являются
        # редактируемыми копиями. Иначе при policy=v1 ZIP вообще не
        # попадал бы в document_native_files, хотя он есть на диске.
        non_dwg = [path for path in native_rel if not path.lower().endswith(".dwg")]
        for link in match_editable_files(
            {path: meta.doc_id for path, meta in documents.items()},
            non_dwg,
        ):
            if link.doc_id in selected_doc_ids:
                continue
            try:
                size = os.path.getsize(os.path.join(self._rd_directory, link.file_path))
            except OSError:
                size = 0
            selected.append(
                (
                    link.doc_id,
                    link.file_path,
                    link.extension,
                    size,
                    link.match_kind,
                    link.confidence,
                    now,
                )
            )
            selected_doc_ids.add(link.doc_id)
        if self._editable_repository is not None:
            self._write_editable(selected)
        else:
            self._native_repository.replace_all(selected)
        if on_progress is not None:
            on_progress(len(matches), len(matches))
        return {
            "native": len(native_rel),
            "matched": len(selected),
            "audit": len(matches),
            "audit_unmatched": sum(1 for match in matches if not match.pdf_path),
            "skipped": 0,
        }

    @staticmethod
    def _primary_candidates(
        candidates: list[EditableMatch],
    ) -> list[EditableMatch]:
        chosen: dict[str, EditableMatch] = {}
        for item in candidates:
            current = chosen.get(item.doc_id)
            if current is None:
                chosen[item.doc_id] = item
                continue
            current_archive = getattr(current, "role", "") == "archive"
            item_archive = getattr(item, "role", "") == "archive"
            if (current_archive and not item_archive) or (
                current_archive == item_archive and item.confidence > current.confidence
            ):
                chosen[item.doc_id] = item
        return list(chosen.values())

    def _write_editable_candidates(self, candidates: list[EditableMatch]) -> None:
        repository = self._editable_repository
        if repository is None:
            return
        primary = {item.doc_id: item for item in self._primary_candidates(candidates)}
        now = datetime.now(UTC).isoformat()
        rows = []
        for item in candidates:
            is_primary = 1 if primary.get(item.doc_id) is item else 0
            try:
                size = os.path.getsize(os.path.join(self._rd_directory, item.file_path))
            except OSError:
                size = 0
            rows.append(
                (
                    item.doc_id,
                    item.file_path,
                    item.extension,
                    item.role,
                    item.variant,
                    is_primary,
                    size,
                    item.match_kind,
                    item.confidence,
                    now,
                )
            )
        repository.replace_all(rows)

    def _write_editable(self, rows: list[tuple]) -> None:
        repository = self._editable_repository
        if repository is None:
            return
        repository.replace_all(
            [
                (row[0], row[1], row[2], "primary_native", "", 1, row[3], row[4], row[5], row[6])
                for row in rows
            ]
        )

    @staticmethod
    def _choose_native(pdf_path: str, candidates: list[DwgPdfMatch]) -> DwgPdfMatch | None:
        """Детерминированно выбирает DWG для одной PDF."""
        pdf_profile = parse_profile(pdf_path)

        def rank(item: DwgPdfMatch) -> tuple[float, int, int, int, str]:
            dwg_path = item.dwg_path
            profile = parse_profile(dwg_path)
            score = item.confidence
            if pdf_profile.variant_kind == "translation":
                score += 3.0 if profile.variant_kind == "translation" else 0.0
                score += 1.0 if profile.variant_lang in {"en", "eng", "env"} else 0.0
            elif pdf_profile.variant_kind == "":
                score += 3.0 if not profile.variant_kind else 0.0
            same_parent = int(_parent(dwg_path) == _parent(pdf_path))
            same_top = int(_top(dwg_path) == _top(pdf_path))
            return (-score, -same_parent, -same_top, len(dwg_path), dwg_path.casefold())

        if not candidates:
            return None
        return sorted(candidates, key=rank)[0]


def _parent(path: str) -> str:
    return str(PureWindowsPath(path).parent)


def _top(path: str) -> str:
    return path.replace("\\", "/").split("/")[0]
