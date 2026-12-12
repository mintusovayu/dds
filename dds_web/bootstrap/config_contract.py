"""Контракт config.json: валидация, пути и runtime-переопределения."""

from __future__ import annotations

import copy
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dds_core.domain import config as core_config

CONFIG_VERSION = 1
SUPPORTED_CONFIG_VERSIONS = frozenset({1})
_PATH_KEYS = (
    "db_path",
    "log_directory",
    "rd_directory",
    "modules_directory",
    "tqr_registry_path",
    "reference_data_path",
)
_DEFAULTS = {
    "db_path": "dds_base/dds_database.db",
    "log_directory": "dds_logs",
    "modules_directory": "dds_modules",
    "reference_data_path": "docs/default_references.json",
}
_AUTO_WORKER_KEYS = {
    "scan_extract_workers",
    "scan_hash_workers",
    "scan_executor_max_workers",
    "api_executor_max_workers",
}
_RUNTIME_BOOL_KEYS = {"strict_layout"}
_RUNTIME_INT_KEYS = {
    "scan_extract_workers": "SCAN_EXTRACT_WORKERS",
    "scan_hash_workers": "SCAN_HASH_WORKERS",
    "scan_executor_max_workers": "SCAN_EXECUTOR_MAX_WORKERS",
    "api_executor_max_workers": "API_EXECUTOR_MAX_WORKERS",
    "max_document_size_mb": "MAX_DOCUMENT_SIZE_MB",
    "max_document_pages": "MAX_DOCUMENT_PAGES",
    "scan_commit_interval": "SCAN_COMMIT_INTERVAL",
}


class ConfigError(ValueError):
    """Конфигурация не соответствует контракту."""


@dataclass(frozen=True)
class ConfigCheck:
    """Результат проверки config."""

    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    resolved: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def _auto_worker_value(key: str) -> int:
    """Подбирает число worker'ов по числу CPU, не превышая текущий cap."""
    cpu = max(1, os.cpu_count() or 1)
    if key == "scan_extract_workers":
        return min(core_config.SCAN_EXTRACT_WORKERS, max(1, cpu - 1))
    if key == "scan_hash_workers":
        return min(core_config.SCAN_HASH_WORKERS, max(2, cpu * 2))
    if key == "scan_executor_max_workers":
        return min(core_config.SCAN_EXECUTOR_MAX_WORKERS, max(4, cpu * 4))
    if key == "api_executor_max_workers":
        return min(core_config.API_EXECUTOR_MAX_WORKERS, max(4, cpu * 4))
    raise ConfigError(f"auto не поддерживается для runtime.{key}")


def _config_dir(config_path: str) -> Path:
    return Path(config_path).expanduser().resolve().parent


def _resolve_value(value: object, base_dir: Path) -> str:
    text = str(value).strip()
    if not text or text == ":memory:":
        return text
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    return str(path.resolve())


def resolve_path_value(value: object, config_path: str) -> str:
    """Разрешает один путь относительно каталога config.json."""
    return _resolve_value(value, _config_dir(config_path))


def resolve_config_paths(config: dict[str, Any], config_path: str) -> dict[str, Any]:
    """Копия config, в которой все файловые пути абсолютны.

    Относительные пути разрешаются от каталога config.json, а не от cwd.
    """
    resolved = copy.deepcopy(config)
    dds = resolved.setdefault("dds", {})
    if not isinstance(dds, dict):
        raise ConfigError("Секция dds должна быть объектом.")
    base_dir = _config_dir(config_path)
    for key in _PATH_KEYS:
        value = dds.get(key)
        if value is None:
            if key in _DEFAULTS:
                dds[key] = _resolve_value(_DEFAULTS[key], base_dir)
            continue
        dds[key] = _resolve_value(value, base_dir)
    return resolved


def _is_writable_directory(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    return os.access(path, os.W_OK)


def _check_paths(dds: dict[str, Any], warnings: list[str], *, require_rd: bool = True) -> list[str]:
    errors: list[str] = []
    db_value = str(dds.get("db_path") or "").strip()
    if not db_value:
        errors.append("dds.db_path не задан.")
    elif db_value != ":memory:":
        db_path = Path(db_value)
        parent = db_path.parent
        if not _is_writable_directory(parent):
            errors.append(f"Каталог БД недоступен для записи: {parent}")
        elif db_path.exists() and not os.access(db_path, os.R_OK):
            errors.append(f"Файл БД недоступен для чтения: {db_path}")

    log_value = str(dds.get("log_directory") or "").strip()
    if not log_value:
        errors.append("dds.log_directory не задан.")
    elif not _is_writable_directory(Path(log_value)):
        errors.append(f"Каталог логов недоступен для записи: {log_value}")

    rd_value = str(dds.get("rd_directory") or "").strip()
    if not rd_value and require_rd:
        errors.append("dds.rd_directory не задан.")
    elif rd_value and not Path(rd_value).is_dir():
        errors.append(f"Каталог РД не существует: {rd_value}")
    elif not os.access(rd_value, os.R_OK):
        errors.append(f"Каталог РД недоступен для чтения: {rd_value}")

    modules_value = str(dds.get("modules_directory") or "").strip()
    if modules_value and not Path(modules_value).is_dir():
        warnings.append(f"Каталог модулей отсутствует: {modules_value}")

    registry_value = str(dds.get("tqr_registry_path") or "").strip()
    if registry_value and not Path(registry_value).is_file():
        warnings.append(f"Реестр TQR не найден: {registry_value}")

    reference_value = str(dds.get("reference_data_path") or "").strip()
    if reference_value and not Path(reference_value).is_file():
        warnings.append(f"Reference data не найден: {reference_value}")

    for label, directory in (
        ("БД", Path(db_value).parent if db_value and db_value != ":memory:" else None),
        ("логов", Path(log_value) if log_value else None),
    ):
        if directory is None or not directory.exists():
            continue
        try:
            free = shutil.disk_usage(directory).free
        except OSError:
            continue
        if free < 100 * 1024 * 1024:
            warnings.append(f"Мало свободного места для {label}: {free // (1024 * 1024)} МБ")
    return errors


def validate_config(
    config: dict[str, Any],
    config_path: str,
    *,
    require_rd: bool = True,
    check_paths: bool = True,
) -> ConfigCheck:
    """Проверяет структуру config и (опционально) файловые пути."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(config, dict):
        return ConfigCheck(errors=("Корень config.json должен быть объектом.",))

    version = config.get("config_version", CONFIG_VERSION)
    if not isinstance(version, int) or version not in SUPPORTED_CONFIG_VERSIONS:
        errors.append(
            f"Неподдерживаемая версия config: {version!r}; "
            f"поддерживается {sorted(SUPPORTED_CONFIG_VERSIONS)}"
        )

    dds = config.get("dds")
    if not isinstance(dds, dict):
        return ConfigCheck(errors=("Секция dds должна быть объектом.",))
    resolved = resolve_config_paths(config, config_path)
    resolved_dds = resolved["dds"]

    for key in ("host", "port"):
        raw = dds.get(key)
        if raw is None:
            continue
        if key == "host" and not isinstance(raw, str):
            errors.append("dds.host должен быть строкой.")
        if key == "port":
            try:
                port = int(raw)
            except (TypeError, ValueError):
                errors.append("dds.port должен быть числом.")
            else:
                if not 1 <= port <= 65535:
                    errors.append("dds.port должен быть в диапазоне 1..65535.")

    if not str(dds.get("rd_directory") or "").strip() and require_rd:
        errors.append("dds.rd_directory не задан.")

    if "backup_keep" in dds:
        try:
            backup_keep = int(dds["backup_keep"])
        except (TypeError, ValueError):
            errors.append("dds.backup_keep должен быть целым числом.")
        else:
            if backup_keep < 0:
                errors.append("dds.backup_keep должен быть >= 0.")

    if check_paths:
        errors.extend(_check_paths(resolved_dds, warnings, require_rd=require_rd))

    observability = config.get("observability")
    if observability is not None:
        try:
            from dds_web.observability import parse_thresholds

            parse_thresholds(config)
        except ValueError as exc:
            errors.append(f"observability: {exc}")

    security = config.get("security")
    if security is not None:
        try:
            from dds_web.security import parse_security_settings

            parse_security_settings(config)
        except ValueError as exc:
            errors.append(f"security: {exc}")

    runtime = config.get("runtime")
    if runtime is not None:
        if not isinstance(runtime, dict):
            errors.append("runtime должен быть объектом.")
        else:
            for key, value in runtime.items():
                if key in _RUNTIME_BOOL_KEYS:
                    if not isinstance(value, bool):
                        errors.append(f"runtime.{key} должен быть boolean.")
                    continue
                if key not in _RUNTIME_INT_KEYS:
                    warnings.append(f"Неизвестный runtime-параметр: {key}")
                    continue
                if value == "auto" and key in _AUTO_WORKER_KEYS:
                    continue
                try:
                    number = int(value)
                except (TypeError, ValueError):
                    errors.append(f"runtime.{key} должен быть целым числом.")
                else:
                    if number <= 0:
                        errors.append(f"runtime.{key} должен быть > 0.")

    return ConfigCheck(tuple(errors), tuple(warnings), resolved)


def load_and_validate_config(
    config_path: str,
    *,
    require_rd: bool = True,
    check_paths: bool = True,
) -> ConfigCheck:
    """Загружает config и проверяет его контракт."""
    from .config_runtime import load_config

    config = load_config(config_path)
    return validate_config(
        config,
        config_path,
        require_rd=require_rd,
        check_paths=check_paths,
    )


def apply_runtime_overrides(config: dict[str, Any]) -> list[str]:
    """Применяет runtime-параметры из config к core_config.

    Возвращает предупреждения о неизвестных ключах.
    """
    warnings: list[str] = []
    runtime = config.get("runtime")
    if runtime is None:
        return warnings
    if not isinstance(runtime, dict):
        raise ConfigError("runtime должен быть объектом.")
    for key, value in runtime.items():
        if str(key) in _RUNTIME_BOOL_KEYS:
            if not isinstance(value, bool):
                raise ConfigError(f"runtime.{key} должен быть boolean.")
            continue
        attr = _RUNTIME_INT_KEYS.get(str(key))
        if attr is None:
            warnings.append(f"Неизвестный runtime-параметр: {key}")
            continue
        if value == "auto" and key in _AUTO_WORKER_KEYS:
            setattr(core_config, attr, _auto_worker_value(str(key)))
            continue
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"runtime.{key} должен быть целым числом.") from exc
        if number <= 0:
            raise ConfigError(f"runtime.{key} должен быть > 0.")
        setattr(core_config, attr, number)
    return warnings


def format_check(check: ConfigCheck) -> str:
    lines: list[str] = []
    for error in check.errors:
        lines.append(f"ERROR: {error}")
    for warning in check.warnings:
        lines.append(f"WARNING: {warning}")
    if check.ok:
        lines.append("OK: config.json соответствует контракту.")
    return "\n".join(lines)
