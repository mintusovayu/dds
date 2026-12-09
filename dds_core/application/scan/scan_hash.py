"""Ленивое хеширование и атомарное назначение doc_id."""

from __future__ import annotations

import threading
import uuid

from ...domain import config
from ...domain.documents import ITextIndexer
from ...domain.models import HashOutcome, HashResult
from ...domain.scanning import IDocumentCache, IHasher, IScanner


class FileHashService:
    """Решает, нужно ли индексировать файл, и резервирует doc_id."""

    def __init__(
        self,
        scanner: IScanner,
        hasher: IHasher,
        document_cache: IDocumentCache | None,
        indexer: ITextIndexer,
    ) -> None:
        self._scanner = scanner
        self._hasher = hasher
        self._document_cache = document_cache
        self._indexer = indexer
        self._hash_registry_lock = threading.Lock()

    def hash_file(self, file_path: str, rd_directory: str) -> HashResult:
        try:
            file_info = self._scanner.get_file_info(file_path)
            relative_path = self._scanner.get_relative_path(
                file_path,
                rd_directory,
            )

            cached: tuple[str, str, int, str] | None
            if self._document_cache is not None:
                cached = self._document_cache.get_by_path(relative_path)
            else:
                cached = self._indexer.get_document_metadata(relative_path)

            cached_doc_id: str = ""
            cached_size: int = 0
            cached_mtime: str = ""
            if cached is not None:
                cached_doc_id, _cached_hash, cached_size, cached_mtime = cached

            current_size = file_info.get("file_size", 0)
            current_mtime = file_info.get("last_modified", "")

            if cached is not None and cached_size == current_size and cached_mtime == current_mtime:
                return HashResult(
                    outcome=HashOutcome.SKIPPED_UNCHANGED,
                    abs_file_path=file_path,
                    relative_path=relative_path,
                    file_size=current_size,
                    last_modified=current_mtime,
                )

            file_bytes: bytes | None = None
            compute_with_bytes = getattr(self._hasher, "compute_hash_with_bytes", None)
            if callable(compute_with_bytes):
                file_hash, file_bytes = compute_with_bytes(
                    file_path,
                    config.HASH_STREAM_CACHE_MAX_BYTES,
                )
            else:
                file_hash = self._hasher.compute_hash(file_path)

            resolved_doc_id, is_duplicate = self._resolve_doc_for_hash(
                file_hash,
                cached_doc_id,
            )
            if is_duplicate:
                # A changed file can become a duplicate of another file.
                # The old path must not keep its previous searchable row.
                if cached_doc_id:
                    self._indexer.remove_document(cached_doc_id)
                return HashResult(
                    outcome=HashOutcome.DUPLICATE,
                    abs_file_path=file_path,
                    relative_path=relative_path,
                    file_hash=file_hash,
                    file_size=current_size,
                    last_modified=current_mtime,
                )
            if resolved_doc_id is None:
                raise RuntimeError("Не удалось назначить doc_id для файла.")
            return HashResult(
                outcome=HashOutcome.TO_INDEX,
                abs_file_path=file_path,
                relative_path=relative_path,
                file_hash=file_hash,
                file_size=current_size,
                last_modified=current_mtime,
                doc_id=resolved_doc_id,
                file_bytes=file_bytes,
            )
        except Exception as e:
            try:
                failed_relative_path = self._scanner.get_relative_path(
                    file_path,
                    rd_directory,
                )
            except Exception:
                failed_relative_path = file_path
            return HashResult(
                outcome=HashOutcome.ERROR,
                abs_file_path=file_path,
                relative_path=failed_relative_path,
                error_message=str(e),
            )

    def _resolve_doc_for_hash(
        self,
        file_hash: str,
        cached_doc_id: str,
    ) -> tuple[str | None, bool]:
        with self._hash_registry_lock:
            if self._document_cache is not None:
                existing_by_hash = self._document_cache.get_doc_id_by_hash(file_hash)
            else:
                existing_by_hash = self._indexer.get_document_by_hash(file_hash)
            if existing_by_hash is not None:
                return None, True
            if cached_doc_id:
                if self._document_cache is not None:
                    self._document_cache.register_hash(file_hash, cached_doc_id)
                return cached_doc_id, False
            new_doc_id = str(uuid.uuid4())
            if self._document_cache is not None:
                self._document_cache.register_hash(file_hash, new_doc_id)
            return new_doc_id, False
