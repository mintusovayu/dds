"""Схемы состояния индексации."""

from __future__ import annotations

from pydantic import BaseModel


class IndexStatusResponse(BaseModel):
    state: str
    total_files_in_directory: int
    indexed_files: int
    duplicate_files_on_disk: int
    new_files: int
    modified_files: int
    unindexed_files: int
    excluded_files: int = 0
    search_available: bool
    message: str
    progress_percent: float
    is_fully_indexed: bool
    refreshing: bool = False
