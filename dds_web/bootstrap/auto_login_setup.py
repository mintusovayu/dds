"""Парсинг и валидация конфигурации auto-login."""

from __future__ import annotations

from dds_web.auth import AuthService
from dds_web.auto_login import (
    AutoLoginConfig,
    parse_auto_login_config,
    validate_auto_login_config,
)


def configure_auto_login(
    config: dict,
    auth_service: AuthService,
) -> AutoLoginConfig:
    """Возвращает валидную конфигурацию auto-login и печатает статус."""
    raw = config.get("auth", {}).get("auto_login", {})
    try:
        auto_login_config = parse_auto_login_config(raw)
    except ValueError as e:
        raise RuntimeError(f"Некорректная конфигурация auto_login: {e}") from e

    for warning in validate_auto_login_config(auto_login_config, auth_service):
        print(f"WARNING:  {warning}")

    if auto_login_config.enabled:
        print(
            f"INFO:     Автологин включён: "
            f"сетей={len(auto_login_config.allowed_networks)}, "
            f"IP-адресов={len(auto_login_config.ip_user_map)}"
        )
    else:
        print("INFO:     Автологин отключён")
    return auto_login_config
