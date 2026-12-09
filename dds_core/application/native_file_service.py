"""Deprecated compatibility import for EditableFileService."""

from .editable_file_service import EditableFileService

NativeFileService = EditableFileService

__all__ = ["EditableFileService", "NativeFileService"]
