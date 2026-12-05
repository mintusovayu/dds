"""Модели пользователей и сессий DDS."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class UserRole(StrEnum):
    """Роль пользователя."""

    ADMIN = "admin"
    USER = "user"


@dataclass
class User:
    """Пользователь системы."""

    username: str
    password_hash: str
    salt: str
    role: UserRole = UserRole.USER


@dataclass
class Session:
    """Сессия пользователя."""

    token: str
    username: str
    role: UserRole
    created_at: float
    expires_at: float
    is_auto: bool = False
