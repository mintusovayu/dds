"""Схемы auth/debug."""

from __future__ import annotations

from pydantic import BaseModel


class ChangePasswordRequest(BaseModel):
    username: str
    old_password: str
    new_password: str


class ChangePasswordResponse(BaseModel):
    message: str


class DebugEvent(BaseModel):
    event_type: str
    category: str | None = None
    value: str | None = None
    details: dict | None = None


class DebugFilterResponse(BaseModel):
    status: str
