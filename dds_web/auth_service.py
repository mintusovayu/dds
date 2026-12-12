"""Сервис аутентификации DDS."""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from collections.abc import Iterator, MutableMapping
from typing import Protocol

from dds_core.domain import config as core_config
from dds_core.domain.auth_store import IAuthStore

from .auth_models import Session, User, UserRole

_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
"""
Регулярное выражение для проверки hex-формата хеша пароля.

Соответствует результату ``hashlib.pbkdf2_hmac("sha256", ...).hex()``:
64 hex-символа нижнего регистра. Используется в
``AuthService.add_user_with_hash`` для валидации хешей, полученных
из внешних источников (переменных окружения). Отклоняет пустые
строки, хеши другого алгоритма и произвольный мусор.
"""


class AuthServiceProtocol(Protocol):
    """Минимальный контракт сервиса аутентификации для dependency-инъекции."""

    @property
    def session_ttl(self) -> int: ...

    def change_password(self, username: str, old_password: str, new_password: str) -> None: ...

    def login(self, username: str, password: str) -> str: ...

    def logout(self, token: str) -> None: ...

    def validate_session(self, token: str) -> Session | None: ...

    def create_session_for_user(self, username: str, is_auto: bool = True) -> str: ...

    def user_exists(self, username: str) -> bool: ...

    def get_user_role(self, username: str) -> UserRole | None: ...

    def revoke_sessions_for_user(self, username: str, except_token: str | None = None) -> int: ...

    def cleanup_expired_sessions(self) -> int: ...


class _StoreUserMap(MutableMapping[str, User]):
    """Mapping-адаптер пользователей поверх общего хранилища."""

    def __init__(self, store: IAuthStore) -> None:
        self._store = store

    def __getitem__(self, username: str) -> User:
        row = self._store.get_user(username)
        if row is None:
            raise KeyError(username)
        return User(
            username=str(row["username"]),
            password_hash=str(row["password_hash"]),
            salt=str(row["salt"]),
            role=UserRole(str(row["role"])),
        )

    def __setitem__(self, username: str, user: User) -> None:
        self._store.put_user(
            username,
            {
                "password_hash": user.password_hash,
                "salt": user.salt,
                "role": user.role.value,
            },
        )

    def __delitem__(self, username: str) -> None:
        self._store.delete_user(username)

    def __iter__(self) -> Iterator[str]:
        return iter(self._store.users())

    def __len__(self) -> int:
        return len(self._store.users())


class _StoreSessionMap(MutableMapping[str, Session]):
    """Mapping-адаптер сессий поверх общего хранилища."""

    def __init__(self, store: IAuthStore) -> None:
        self._store = store

    def __getitem__(self, token: str) -> Session:
        row = self._store.get_session(token)
        if row is None:
            raise KeyError(token)
        return Session(
            token=str(row["token"]),
            username=str(row["username"]),
            role=UserRole(str(row["role"])),
            created_at=float(row["created_at"]),
            expires_at=float(row["expires_at"]),
            is_auto=bool(row.get("is_auto")),
        )

    def __setitem__(self, token: str, session: Session) -> None:
        self._store.put_session(
            token,
            {
                "username": session.username,
                "role": session.role.value,
                "created_at": session.created_at,
                "expires_at": session.expires_at,
                "is_auto": session.is_auto,
            },
        )

    def __delitem__(self, token: str) -> None:
        self._store.delete_session(token)

    def __iter__(self) -> Iterator[str]:
        return iter(self._store.sessions())

    def __len__(self) -> int:
        return len(self._store.sessions())


class AuthService:
    """Сервис аутентификации и авторизации.

    Управляет пользователями, сессиями и проверкой прав доступа.
    Данные хранятся в памяти сервера.

    Парольная политика:

    При добавлении пользователя пароль проверяется на соответствие
    минимальным требованиям надёжности. Проверка выполняется
    методом ``_validate_password_strength()``.

    +----------------------------------+----------------------------------+
    | Правило                          | Описание                         |
    +==================================+==================================+
    | Минимальная длина                | Не менее                         |
    |                                  | ``core_config.PASSWORD_MIN_LENGTH``|
    |                                  | символов.                        |
    +----------------------------------+----------------------------------+
    | Чёрный список                    | Пароль не входит в               |
    |                                  | ``core_config.PASSWORD_COMMON_   |
    |                                  | BLACKLIST``.                     |
    +----------------------------------+----------------------------------+
    | Совпадение с логином             | Пароль не совпадает с            |
    |                                  | ``username`` (без учёта          |
    |                                  | регистра).                       |
    +----------------------------------+----------------------------------+
    | Чисто цифровой                   | Пароль не состоит исключительно  |
    |                                  | из цифр.                         |
    +----------------------------------+----------------------------------+

    Поддержка env-паролей (скорректированный план):

    Метод ``add_user_with_hash()`` позволяет добавить пользователя
    с готовым хешем и солью, минуя проверку пароля в открытом виде.
    Формат хеша фиксирован (PBKDF2-HMAC-SHA256, 64 hex-символа),
    валидируется через ``_HASH_PATTERN``. Используется в
    ``dds_web/lifespan.py::create_auth_service`` для поддержки
    переменных окружения ``DDS_USER_<NAME>_PASSWORD_HASH`` и
    ``DDS_USER_<NAME>_PASSWORD_SALT``.

    Смена пароля:

    Метод ``change_password()`` позволяет сменить пароль
    пользователя. Новый пароль проходит полную валидацию
    по парольной политике. При каждой смене пароля генерируется
    новая соль.

    Автологин по IP-адресу:

    Метод ``create_session_for_user()`` создаёт сессию без
    проверки пароля. Используется как автологином, так и
    парольным входом (``login`` делегирует в него). Флаг
    ``is_auto`` различает источник сессии.

    Пример использования::

        auth = AuthService(session_ttl_seconds=3600)
        auth.add_user("admin", "SecureP@ss123", UserRole.ADMIN)
        token = auth.login("admin", "SecureP@ss123")
        user = auth.validate_session(token)

        # Добавление с готовым хешем (из env).
        auth.add_user_with_hash(
            "user1",
            "a1b2...64hex",
            "deadbeef...salt",
            UserRole.USER,
        )

        # Смена пароля
        auth.change_password("admin", "SecureP@ss123", "NewSecureP@ss456")

        # Создание сессии без пароля (для автологина)
        token_auto = auth.create_session_for_user("admin", is_auto=True)

        # Проверка существования пользователя
        if auth.user_exists("admin"):
            ...

    Attributes:

    +---------------------+------------------------------------------+
    | Атрибут             | Описание                                 |
    +=====================+==========================================+
    | ``_users``          | Словарь пользователей.                   |
    |                     | Ключ — ``username``.                     |
    +---------------------+------------------------------------------+
    | ``_sessions``       | Словарь активных сессий.                 |
    |                     | Ключ — ``token``.                        |
    +---------------------+------------------------------------------+
    | ``_session_ttl``    | Время жизни сессии в секундах.           |
    +---------------------+------------------------------------------+
    """

    def __init__(
        self,
        session_ttl_seconds: int = 3600,
        store: IAuthStore | None = None,
    ) -> None:
        """Инициализирует сервис аутентификации.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Инициализация пустого словаря ``_users``.           |
        +---+-----------------------------------------------------+
        | 2 | Инициализация пустого словаря ``_sessions``.        |
        +---+-----------------------------------------------------+
        | 3 | Сохранение ``session_ttl_seconds``.                 |
        +---+-----------------------------------------------------+

        Args:
            session_ttl_seconds: Время жизни сессии в секундах.
                По умолчанию 3600 (1 час).
        """
        self._users: MutableMapping[str, User] = _StoreUserMap(store) if store is not None else {}
        self._sessions: MutableMapping[str, Session] = (
            _StoreSessionMap(store) if store is not None else {}
        )
        self._session_ttl = session_ttl_seconds

    @property
    def session_ttl(self) -> int:
        """Возвращает время жизни сессии в секундах.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Возврат ``_session_ttl``.                           |
        +---+-----------------------------------------------------+

        Returns:
            Текущее значение ``_session_ttl``.
        """
        return self._session_ttl

    def add_user(
        self,
        username: str,
        password: str,
        role: UserRole = UserRole.USER,
    ) -> None:
        """Добавляет пользователя с проверкой надёжности пароля.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Проверка уникальности ``username``.                 |
        +---+-----------------------------------------------------+
        | 2 | Проверка надёжности пароля через                    |
        |   | ``_validate_password_strength()``.                  |
        +---+-----------------------------------------------------+
        | 3 | Генерация соли через ``secrets.token_hex(16)``.     |
        +---+-----------------------------------------------------+
        | 4 | Хеширование пароля через ``_hash_password()``.      |
        +---+-----------------------------------------------------+
        | 5 | Сохранение пользователя в ``_users``.               |
        +---+-----------------------------------------------------+

        Args:
            username: Имя пользователя (уникальное).
            password: Пароль в открытом виде (хешируется).
            role: Роль пользователя.

        Raises:
            ValueError: Если пользователь с таким именем уже
                существует.
            ValueError: Если пароль не соответствует требованиям
                надёжности. Сообщение содержит описание нарушения.
        """
        if username in self._users:
            raise ValueError(f"Пользователь уже существует: {username}")

        self._validate_password_strength(username, password)

        salt = secrets.token_hex(16)
        password_hash = self._hash_password(password, salt)

        self._users[username] = User(
            username=username,
            password_hash=password_hash,
            salt=salt,
            role=role,
        )

    def add_user_with_hash(
        self,
        username: str,
        password_hash: str,
        salt: str,
        role: UserRole = UserRole.USER,
    ) -> None:
        """Добавляет пользователя с готовым хешем и солью.

        Используется для поддержки env-паролей: хеш и соль
        передаются извне (например, из переменных окружения
        ``DDS_USER_<NAME>_PASSWORD_HASH`` и
        ``DDS_USER_<NAME>_PASSWORD_SALT``), минуя ввод пароля
        в открытом виде.

        Формат ``password_hash`` фиксирован: PBKDF2-HMAC-SHA256,
        100 000 итераций, hex-encoded (64 символа). Валидация
        выполняется через ``_HASH_PATTERN``. Другие алгоритмы
        и длины хеша отклоняются.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Проверка уникальности ``username``.                 |
        +---+-----------------------------------------------------+
        | 2 | Валидация формата ``password_hash`` через           |
        |   | ``_HASH_PATTERN`` (64 hex-символа).                 |
        +---+-----------------------------------------------------+
        | 3 | Валидация формата ``salt`` (непустая строка,        |
        |   | минимум 16 символов).                               |
        +---+-----------------------------------------------------+
        | 4 | Сохранение пользователя в ``_users``.               |
        +---+-----------------------------------------------------+

        Примечание:
            Парольная политика (``_validate_password_strength``)
            здесь не применяется: проверка пароля в открытом виде
            невозможна. Ответственность за надёжность пароля
            лежит на администраторе, задавшем хеш во внешнем
            источнике.

        Args:
            username: Имя пользователя (уникальное).
            password_hash: Хеш пароля в hex-формате (64 символа
                нижнего регистра), полученный через
                ``hashlib.pbkdf2_hmac("sha256", ...).hex()``.
            salt: Соль, использованная при хешировании. Строка
                длиной не менее 16 символов (обычно результат
                ``secrets.token_hex(16)``).
            role: Роль пользователя.

        Raises:
            ValueError: Если пользователь с таким именем уже
                существует.
            ValueError: Если ``password_hash`` не соответствует
                формату (не 64 hex-символа).
            ValueError: Если ``salt`` пустой или короче 16 символов.
        """
        if username in self._users:
            raise ValueError(f"Пользователь уже существует: {username}")

        if not _HASH_PATTERN.match(password_hash):
            raise ValueError(
                f"Неверный формат password_hash для '{username}': "
                f"ожидается 64 hex-символа (PBKDF2-HMAC-SHA256)."
            )

        if not salt or len(salt) < 16:
            raise ValueError(f"Неверный формат salt для '{username}': минимум 16 символов.")

        self._users[username] = User(
            username=username,
            password_hash=password_hash,
            salt=salt,
            role=role,
        )

    def get_user_role(self, username: str) -> UserRole | None:
        """Return the stored role, or ``None`` for an unknown user."""
        user = self._users.get(username)
        return user.role if user is not None else None

    def user_exists(self, username: str) -> bool:
        """Проверяет существование пользователя.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Проверка наличия ``username`` в ``_users``.         |
        +---+-----------------------------------------------------+
        | 2 | Возврат результата.                                 |
        +---+-----------------------------------------------------+

        Примечание:
            Метод не проверяет пароль и не выполняет никаких
            ресурсоёмких операций. Используется в модуле
            ``auto_login.py`` для валидации ``ip_user_map``
            при старте приложения и при резолве IP-адреса в
            username.

        Args:
            username: Имя пользователя.

        Returns:
            ``True``, если пользователь зарегистрирован.
            ``False`` в противном случае.
        """
        return username in self._users

    def change_password(
        self,
        username: str,
        old_password: str,
        new_password: str,
    ) -> None:
        """Меняет пароль пользователя.

        Проверяет текущий пароль, валидирует новый пароль по
        парольной политике и выполняет замену хеша. При каждой
        смене пароля генерируется новая соль.

        Операции:

        +----+-----------------------------------------------------+
        | №  | Описание                                            |
        +====+=====================================================+
        | 1  | Поиск пользователя по ``username``.                 |
        |    | Если пользователь не найден — выбрасывается       |
        |    | ``ValueError``.                                 |
        +----+-----------------------------------------------------+
        | 2  | Хеширование ``old_password`` с сохранённой        |
        |    | солью пользователя через ``_hash_password()``.    |
        +----+-----------------------------------------------------+
        | 3  | Сравнение хеша старого пароля с сохранённым       |
        |    | через ``secrets.compare_digest()`` для            |
        |    | предотвращения timing-атак. Если хеши не          |
        |    | совпадают — выбрасывается ``ValueError``.         |
        +----+-----------------------------------------------------+
        | 4  | Валидация нового пароля через                     |
        |    | ``_validate_password_strength()``. Если пароль    |
        |    | не соответствует требованиям — выбрасывается      |
        |    | ``ValueError`` с описанием нарушения.             |
        +----+-----------------------------------------------------+
        | 5  | Генерация новой соли через                        |
        |    | ``secrets.token_hex(16)``.                        |
        +----+-----------------------------------------------------+
        | 6  | Хеширование ``new_password`` с новой солью        |
        |    | через ``_hash_password()``.                       |
        +----+-----------------------------------------------------+
        | 7  | Обновление записи пользователя в ``_users``:      |
        |    | замена ``password_hash`` и ``salt``.              |
        +----+-----------------------------------------------------+
        | 8  | Возврат ``None`` (успешная смена пароля).         |
        +----+-----------------------------------------------------+

        Примечание:
        При смене пароля генерируется новая соль. Это предотвращает
        переиспользование старых хешей и обеспечивает защиту
        от атак на основе ранее скомпрометированных данных.

        Примечание:
        Активные сессии пользователя не аннулируются при смене
        пароля. Пользователь продолжает работать в текущей сессии.
        При необходимости аннулирования сессий вызывающий код
        должен выполнить это отдельно.

        Примечание:
        Метод является блокирующей операцией (хеширование пароля
        через ``PBKDF2-HMAC-SHA256`` с 100 000 итераций). При
        вызове из асинхронного контекста должен выполняться
        через ``run_in_executor`` с ``api_executor`` и обёрнут
        в ``run_with_timeout`` с дескриптором ``auth.login``.

        Args:
            username: Имя пользователя, для которого выполняется
                смена пароля.
            old_password: Текущий пароль пользователя для
                подтверждения.
            new_password: Новый пароль. Должен соответствовать
                парольной политике.

        Raises:
            ValueError: Если пользователь не найден.
            ValueError: Если старый пароль неверен.
            ValueError: Если новый пароль не соответствует
                требованиям надёжности. Сообщение содержит
                описание нарушения.
        """
        # Шаг 1: Поиск пользователя
        user = self._users.get(username)
        if user is None:
            raise ValueError(f"Пользователь не найден: {username}")

        # Шаг 2–3: Проверка старого пароля
        old_password_hash = self._hash_password(old_password, user.salt)
        if not secrets.compare_digest(old_password_hash, user.password_hash):
            raise ValueError("Неверный текущий пароль.")

        # Шаг 4: Валидация нового пароля
        self._validate_password_strength(username, new_password)

        # Шаг 5–6: Генерация новой соли и хеширование нового пароля
        new_salt = secrets.token_hex(16)
        new_password_hash = self._hash_password(new_password, new_salt)

        # Шаг 7: Обновление записи пользователя
        self._users[username] = User(
            username=username,
            password_hash=new_password_hash,
            salt=new_salt,
            role=user.role,
        )

    def create_session_for_user(
        self,
        username: str,
        is_auto: bool = True,
    ) -> str | None:
        """Создаёт сессию для пользователя без проверки пароля.

        Единая точка создания сессий. Используется как автологином
        по IP-адресу (``is_auto=True``), так и парольным входом
        (``login`` делегирует в этот метод с ``is_auto=False``).

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Поиск пользователя по ``username``.                 |
        |   | Если не найден — возврат ``None``.                  |
        +---+-----------------------------------------------------+
        | 2 | Генерация токена через ``secrets.token_hex(32)``.   |
        +---+-----------------------------------------------------+
        | 3 | Создание ``Session`` с ``is_auto`` и TTL из         |
        |   | ``_session_ttl``.                                   |
        +---+-----------------------------------------------------+
        | 4 | Сохранение сессии в ``_sessions``.                  |
        +---+-----------------------------------------------------+
        | 5 | Возврат токена.                                     |
        +---+-----------------------------------------------------+

        Примечание:
            Метод не проверяет пароль. Это означает, что
            вызывающий код полностью отвечает за аутентификацию
            пользователя до вызова метода. В текущей архитектуре
            метод вызывается только из двух мест: из ``login``
            (после проверки пароля) и из
            ``auto_login_middleware`` (после проверки IP-адреса).

        Примечание:
            Метод не является потокобезопасным относительно
            параллельных вызовов, но в текущей архитектуре
            DDS работает в single-worker режиме uvicorn,
            и все вызовы происходят в одном event loop.
            Запись в ``_sessions`` атомарна между проверками
            (нет ``await`` внутри метода).

        Args:
            username: Имя пользователя. Должен быть
                зарегистрирован в ``_users``.
            is_auto: Признак автоматического создания сессии.
                ``True`` (по умолчанию) — сессия создана
                автологином. ``False`` — парольным входом.

        Returns:
            Сессионный токен, если пользователь существует.
            ``None``, если пользователь не найден.
        """
        user = self._users.get(username)
        if user is None:
            return None

        token = secrets.token_hex(32)
        now = time.time()

        self._sessions[token] = Session(
            token=token,
            username=username,
            role=user.role,
            created_at=now,
            expires_at=now + self._session_ttl,
            is_auto=is_auto,
        )

        return token

    def login(self, username: str, password: str) -> str:
        """Выполняет вход пользователя.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Поиск пользователя по ``username``.                 |
        +---+-----------------------------------------------------+
        | 2 | Хеширование введённого пароля с солью пользователя. |
        +---+-----------------------------------------------------+
        | 3 | Сравнение хешей через ``secrets.compare_digest()``. |
        +---+-----------------------------------------------------+
        | 4 | Создание сессии через ``create_session_for_user``    |
        |   | с ``is_auto=False``.                                |
        +---+-----------------------------------------------------+
        | 5 | Возврат токена.                                     |
        +---+-----------------------------------------------------+

        Примечание:
            Метод делегирует создание сессии в
            :meth:`create_session_for_user`. Это обеспечивает
            единый путь создания сессий для парольного входа
            и автологина, устраняя дублирование.

        Args:
            username: Имя пользователя.
            password: Пароль в открытом виде.

        Returns:
            Сессионный токен.

        Raises:
            ValueError: Если логин или пароль неверны.
        """
        user = self._users.get(username)
        if user is None:
            # Constant-work dummy check to avoid username enumeration by timing.
            self._hash_password(password, "dds-dummy-salt")
            raise ValueError("Неверный логин или пароль.")

        password_hash = self._hash_password(password, user.salt)

        if not secrets.compare_digest(password_hash, user.password_hash):
            raise ValueError("Неверный логин или пароль.")

        token = self.create_session_for_user(username, is_auto=False)
        if token is None:
            # Защита от гонки: пользователь мог быть удалён между
            # проверками. В текущей архитектуре удаление пользователей
            # не предусмотрено, но ветка оставлена для надёжности.
            raise ValueError("Неверный логин или пароль.")

        return token

    def logout(self, token: str) -> None:
        """Завершает сессию пользователя.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Удаление сессии из ``_sessions`` по ``token``.      |
        +---+-----------------------------------------------------+

        Args:
            token: Сессионный токен.
        """
        self._sessions.pop(token, None)

    def revoke_sessions_for_user(
        self,
        username: str,
        except_token: str | None = None,
    ) -> int:
        """Revoke all sessions of a user, optionally keeping one token."""
        tokens = [
            token
            for token, session in list(self._sessions.items())
            if session.username == username and token != except_token
        ]
        for token in tokens:
            self._sessions.pop(token, None)
        return len(tokens)

    def validate_session(self, token: str) -> Session | None:
        """Проверяет валидность сессии.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Поиск сессии по ``token``.                          |
        +---+-----------------------------------------------------+
        | 2 | Если сессия не найдена → возврат ``None``.          |
        +---+-----------------------------------------------------+
        | 3 | Если сессия истекла → удаление, возврат ``None``.   |
        +---+-----------------------------------------------------+
        | 4 | Возврат сессии.                                     |
        +---+-----------------------------------------------------+

        Args:
            token: Сессионный токен.

        Returns:
            ``Session``, если сессия валидна. ``None``, если сессия
            не найдена или истекла.
        """
        session = self._sessions.get(token)
        if session is None:
            return None

        if time.time() > session.expires_at:
            del self._sessions[token]
            return None

        return session

    def cleanup_expired_sessions(self) -> int:
        """Удаляет истёкшие сессии.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Формирование списка токенов с истёкшим сроком.      |
        +---+-----------------------------------------------------+
        | 2 | Удаление каждой истёкшей сессии.                    |
        +---+-----------------------------------------------------+
        | 3 | Возврат количества удалённых сессий.                |
        +---+-----------------------------------------------------+

        Returns:
            Количество удалённых сессий.
        """
        now = time.time()
        expired = [token for token, session in self._sessions.items() if now > session.expires_at]

        for token in expired:
            del self._sessions[token]

        return len(expired)

    # ------------------------------------------------------------------
    # Внутренние методы
    # ------------------------------------------------------------------

    def _validate_password_strength(
        self,
        username: str,
        password: str,
    ) -> None:
        """Проверяет пароль на соответствие требованиям надёжности.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Проверка минимальной длины:                         |
        |   | ``len(password) >= PASSWORD_MIN_LENGTH``.           |
        +---+-----------------------------------------------------+
        | 2 | Проверка по чёрному списку:                         |
        |   | ``password.lower() not in PASSWORD_COMMON_BLACKLIST``.|
        +---+-----------------------------------------------------+
        | 3 | Проверка совпадения с логином:                      |
        |   | ``password.lower() != username.lower()``.           |
        +---+-----------------------------------------------------+
        | 4 | Проверка чисто цифрового пароля:                    |
        |   | ``not password.isdigit()``.                         |
        +---+-----------------------------------------------------+

        При нарушении любого правила выбрасывается ``ValueError``
        с описанием конкретного нарушения.

        Args:
            username: Имя пользователя (для проверки совпадения).
            password: Пароль для проверки.

        Raises:
            ValueError: Если пароль короче минимальной длины.
            ValueError: Если пароль входит в чёрный список.
            ValueError: Если пароль совпадает с именем пользователя.
            ValueError: Если пароль состоит только из цифр.
        """
        min_length = core_config.PASSWORD_MIN_LENGTH

        if len(password) < min_length:
            raise ValueError(
                f"Пароль слишком короткий: минимальная длина "
                f"{min_length} символов, введено {len(password)}."
            )

        if password.lower() in core_config.PASSWORD_COMMON_BLACKLIST:
            raise ValueError(
                "Пароль входит в список распространённых паролей. "
                "Используйте более надёжный пароль."
            )

        if password.lower() == username.lower():
            raise ValueError("Пароль не должен совпадать с именем пользователя.")

        if password.isdigit():
            raise ValueError(
                "Пароль не должен состоять только из цифр. Добавьте буквы и специальные символы."
            )

    def _hash_password(self, password: str, salt: str) -> str:
        """Хеширует пароль с солью через PBKDF2-HMAC-SHA256.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Вызов ``hashlib.pbkdf2_hmac()`` с 100 000 итераций.|
        +---+-----------------------------------------------------+
        | 2 | Возврат шестнадцатеричной строки хеша.              |
        +---+-----------------------------------------------------+

        Args:
            password: Пароль в открытом виде.
            salt: Соль.

        Returns:
            Шестнадцатеричная строка хеша.
        """
        return hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations=100_000,
        ).hex()
