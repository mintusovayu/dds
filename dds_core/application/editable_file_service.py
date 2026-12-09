"""Compatibility wrapper for EditableFileService."""

from .documents.editable_file_service import EditableFileService

NativeFileService = EditableFileService

__all__ = ["EditableFileService", "NativeFileService"]
