"""Сборка AuthService и env-имён пользователей."""

from __future__ import annotations

import os
import re

from dds_core.domain.auth_store import IAuthStore
from dds_web.auth import AuthService, UserRole

_ENV_NAME_SAFE = re.compile(r"[^A-Za-z0-9_]")
"""Регулярное выражение для нормализации имени env-переменной.

Все символы, кроме латинских букв, цифр и подчёркивания,
заменяются на подчёркивание. Используется в :func:`_env_var_name`.
"""


def _env_var_name(username: str, suffix: str) -> str:
    """Возвращает имя env-переменной для пользователя.

    Нормализация детерминированная: ``username`` приводится к
    верхнему регистру, все символы кроме ``[A-Za-z0-9_]``
    заменяются на ``_``.

    Примеры:

    +-------------------+---------------------------------------+
    | ``username``      | Результат для ``suffix="PASSWORD"``   |
    +===================+=======================================+
    | ``admin``         | ``DDS_USER_ADMIN_PASSWORD``           |
    +-------------------+---------------------------------------+
    | ``john.doe``      | ``DDS_USER_JOHN_DOE_PASSWORD``        |
    +-------------------+---------------------------------------+
    | ``ivan-petrov``   | ``DDS_USER_IVAN_PETROV_PASSWORD``     |
    +-------------------+---------------------------------------+
    | ``иван``          | ``DDS_USER______PASSWORD`` (не        |
    |                   | рекомендуется: используйте латинские  |
    |                   | логины для env-паролей)               |
    +-------------------+---------------------------------------+

    Примечание о коллизиях:
        Разные ``username`` могут дать одинаковое env-имя
        (например, ``john.doe`` и ``john_doe``). Обнаружение
        коллизий — ответственность :func:`create_auth_service`,
        которая выводит WARNING в stdout при старте.

    Args:
        username: Имя пользователя из ``config.json``.
        suffix: Суффикс переменной (``"PASSWORD"``,
            ``"PASSWORD_HASH"``, ``"PASSWORD_SALT"``).

    Returns:
        Имя env-переменной в формате
        ``DDS_USER_<NORMALIZED>_<SUFFIX>``.
    """
    normalized = _ENV_NAME_SAFE.sub("_", username).upper()
    return f"DDS_USER_{normalized}_{suffix}"


def create_auth_service(
    config: dict,
    store: IAuthStore | None = None,
) -> AuthService:
    """Создаёт сервис аутентификации.

    Пароли загружаются из трёх источников в порядке приоритета:

    1. ``DDS_USER_<NAME>_PASSWORD`` — открытый пароль из env.
    2. ``DDS_USER_<NAME>_PASSWORD_HASH`` +
       ``DDS_USER_<NAME>_PASSWORD_SALT`` — готовый хеш и соль
       (PBKDF2-HMAC-SHA256, 64 hex-символа).
    3. Поля ``password_hash`` + ``salt`` в ``config.json`` — для
       установщиков, которые не должны хранить открытый пароль.
    4. Поле ``password`` в ``config.json`` — только для локальной
       разработки.

    Перед загрузкой пользователей проверяется коллизия env-имён:
    если два разных ``username`` дают одинаковое env-имя,
    выводится WARNING (пароль из env будет применён к каждому;
    для разных паролей задайте их в ``config.json``).

    Операции:

    +----+----------------------------------------------------+
    | №  | Описание                                           |
    +====+====================================================+
    | 1  | Создание ``AuthService`` с TTL из конфигурации.    |
    +----+----------------------------------------------------+
    | 2  | Проверка коллизий env-имён для ``PASSWORD``:       |
    |    | построение ``env_name → [usernames]``; WARNING     |
    |    | для записей с несколькими пользователями.          |
    +----+----------------------------------------------------+
    | 3  | Для каждого пользователя из ``config["auth"]       |
    |    | ["users"]``:                                        |
    |    | a. Извлечение ``username``, ``password``, ``role``.|
    |    | b. Пропуск при отсутствии имени.                    |
    |    | c. Определение ``UserRole``.                        |
    |    | d. Чтение env-переменных (``PASSWORD``,              |
    |    |    ``PASSWORD_HASH``, ``PASSWORD_SALT``).           |
    |    | e. Если ``env_password`` — ``add_user``.            |
    |    | f. Иначе если ``env_hash`` и ``env_salt`` —         |
    |    |    ``add_user_with_hash``.                          |
    |    | g. Иначе если ``password`` в config — ``add_user``. |
    |    | h. Иначе — пропуск с сообщением.                    |
    |    | i. При ``ValueError`` — вывод предупреждения.       |
    +----+----------------------------------------------------+
    | 4  | Возврат ``auth_service``.                          |
    +----+----------------------------------------------------+

    Args:
        config: Словарь конфигурации из ``config.json``.

    Returns:
        Экземпляр ``AuthService`` с загруженными пользователями.
    """
    auth_config = config.get("auth", {})
    session_ttl = auth_config.get("session_ttl_seconds", 3600)
    auth_service = AuthService(session_ttl_seconds=session_ttl, store=store)

    # Предварительная проверка коллизий env-имён.
    env_name_to_users: dict[str, list[str]] = {}
    for user_data in auth_config.get("users", []):
        username = user_data.get("username", "")
        if not username:
            continue
        env_name = _env_var_name(username, "PASSWORD")
        env_name_to_users.setdefault(env_name, []).append(username)

    for env_name, users in env_name_to_users.items():
        if len(users) > 1:
            print(
                f"WARNING:  env-имя {env_name} соответствует нескольким "
                f"пользователям: {users}. Env-переменная будет применена "
                f"к каждому; при разных паролях задайте config.json."
            )

    for user_data in auth_config.get("users", []):
        username = user_data.get("username", "")
        if not username:
            continue

        role_str = user_data.get("role", "user")
        role = UserRole.ADMIN if role_str == "admin" else UserRole.USER

        if store is not None and auth_service.user_exists(username):
            print(
                f"INFO:     Пользователь '{username}' уже есть в shared auth store; "
                "пароль из config/env не перезаписывается."
            )
            continue

        env_password = os.environ.get(_env_var_name(username, "PASSWORD"))
        env_hash = os.environ.get(_env_var_name(username, "PASSWORD_HASH"))
        env_salt = os.environ.get(_env_var_name(username, "PASSWORD_SALT"))

        try:
            if env_password:
                auth_service.add_user(username, env_password, role)
                print(
                    f"INFO:     Пароль пользователя '{username}' получен "
                    f"из env {_env_var_name(username, 'PASSWORD')}."
                )
            elif env_hash and env_salt:
                auth_service.add_user_with_hash(username, env_hash, env_salt, role)
                print(
                    f"INFO:     Хеш пароля пользователя '{username}' получен "
                    f"из env {_env_var_name(username, 'PASSWORD_HASH')}."
                )
            else:
                config_hash = str(user_data.get("password_hash") or "")
                config_salt = str(user_data.get("salt") or "")
                if config_hash and config_salt:
                    auth_service.add_user_with_hash(username, config_hash, config_salt, role)
                    print(f"INFO:     Хеш пароля пользователя '{username}' получен из config.json.")
                    continue
                password = user_data.get("password", "")
                if not password:
                    print(
                        f"  ! Пользователь '{username}' пропущен: "
                        f"пароль не задан ни в config.json, ни в env "
                        f"{_env_var_name(username, 'PASSWORD')}."
                    )
                    continue
                auth_service.add_user(username, password, role)
                print(
                    f"  ! Пароль пользователя '{username}' взят из "
                    f"config.json. Для production задайте env "
                    f"{_env_var_name(username, 'PASSWORD')}."
                )
        except ValueError as e:
            print(f"  ✗ Пользователь '{username}' не добавлен: {e}")
            continue

    return auth_service
