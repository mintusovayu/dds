"""Installers may configure PBKDF2 hash/salt instead of plaintext."""

from __future__ import annotations

import hashlib
import secrets

from dds_web.bootstrap.auth_setup import create_auth_service


def test_config_hash_salt_is_accepted() -> None:
    password = "CorrectHorseBatteryStaple!"
    salt = secrets.token_hex(16)
    password_hash = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()
    auth = create_auth_service(
        {
            "auth": {
                "users": [
                    {
                        "username": "admin",
                        "role": "admin",
                        "password_hash": password_hash,
                        "salt": salt,
                    }
                ]
            }
        }
    )
    token = auth.login("admin", password)
    assert auth.validate_session(token) is not None
