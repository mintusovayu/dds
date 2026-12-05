"""Схемы модулей."""

from __future__ import annotations

from pydantic import BaseModel


class ModuleInfoResponse(BaseModel):
    module_name: str
    version: str
    api_version: str
    status: str
    description: str
    scan_phase: str


class ModuleListResponse(BaseModel):
    modules: list[ModuleInfoResponse]
