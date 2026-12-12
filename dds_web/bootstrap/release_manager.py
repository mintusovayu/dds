"""Версионированные релизы DDS: сборка, проверка и переключение."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_EXCLUDED_PARTS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".benchmarks",
    ".render-cache",
    "dds_base",
    "dds_logs",
    "reports",
    "tests",
    ".github",
    ".vscode",
    "dist",
}
_EXCLUDED_SUFFIXES = {
    ".db",
    ".db-wal",
    ".db-shm",
    ".xz",
    ".zst",
    ".zstd",
    ".gz",
    ".log",
    ".pyc",
    ".pyo",
    ".xlsx",
    ".xls",
    ".pdf",
    ".csv",
}
_EXCLUDED_NAMES = {
    "config.json",
    ".env",
    "dds-startup-status.json",
    "requirements-dev.txt",
}

# The release contains only application runtime files.  Everything else
# (tests, data, reports, docs, research tooling, caches) stays in the
# source tree and is never shipped.
_RELEASE_DIRS = {"dds_core", "dds_web", "deploy"}
_RELEASE_ROOT_FILES = {"run.py", "requirements.txt", "config.json.example"}
_RELEASE_EXACT_FILES = {
    "tools/dwg_extract/bin/dds-dwg-extract.exe",
    "tools/dds_backup_job.py",
    "docs/default_references.json",
}


class ReleaseError(ValueError):
    """Ошибка релизного артефакта или переключения."""


@dataclass(frozen=True)
class Manifest:
    version: str
    files: dict[str, dict[str, Any]]
    created_at: str
    manifest_sha256: str = ""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_version(version: str) -> str:
    if not _VERSION_RE.match(version):
        raise ReleaseError(f"Недопустимая версия: {version!r}")
    return version


def _is_release_file(path: Path, root: Path) -> bool:
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    if any(part in _EXCLUDED_PARTS or part.startswith(".") for part in relative.parts):
        return False
    if path.name in _EXCLUDED_NAMES or path.name.startswith("."):
        return False
    relative_posix = relative.as_posix()
    allowed = (
        relative_posix in _RELEASE_EXACT_FILES
        or (len(relative.parts) == 1 and relative_posix in _RELEASE_ROOT_FILES)
        or (bool(relative.parts) and relative.parts[0] in _RELEASE_DIRS)
    )
    if not allowed:
        return False
    name = path.name.lower()
    if name.endswith(tuple(_EXCLUDED_SUFFIXES)):
        return False
    if path.is_symlink():
        return False
    return path.is_file()


def collect_release_files(source_root: str | Path) -> dict[str, dict[str, Any]]:
    """Возвращает manifest-файлы, исключая данные, секреты и кэши."""
    root = Path(source_root)
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(root.rglob("*")):
        if not _is_release_file(path, root):
            continue
        relative = path.relative_to(root).as_posix()
        files[relative] = {
            "sha256": _sha256_file(path),
            "size_bytes": path.stat().st_size,
        }
    if not files:
        raise ReleaseError(f"В каталоге нет файлов для релиза: {root}")
    return files


def _git_metadata(root: Path) -> dict[str, object]:
    """Record provenance without making the build depend on git."""
    try:
        head = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        sha = head.stdout.strip() if head.returncode == 0 else ""
        dirty = bool(status.stdout.strip()) if status.returncode == 0 else True
        return {"git_sha": sha, "git_dirty": dirty}
    except (OSError, subprocess.SubprocessError):
        return {"git_sha": "", "git_dirty": True}


def build_release(
    source_root: str | Path,
    output: str | Path,
    version: str,
    *,
    require_clean: bool = False,
) -> dict[str, Any]:
    """Собирает воспроизводимый zip-архив и внешний SHA-256.

    ``require_clean`` включает обязательную проверку чистоты git-дерева.
    CLI release manager включает её по умолчанию; низкоуровневый вызов
    оставлен совместимым, чтобы тесты могли собирать архивы из temp-каталогов.
    """
    version = _safe_version(version)
    root = Path(source_root).resolve()
    metadata = _git_metadata(root)
    if require_clean and metadata.get("git_dirty"):
        raise ReleaseError("git worktree dirty: commit/stash changes or pass --allow-dirty")
    output_path = Path(output).resolve()
    output_path.mkdir(parents=True, exist_ok=True)
    files = collect_release_files(root)
    manifest = {
        "format": 1,
        "version": version,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        **metadata,
        "files": files,
    }
    manifest_bytes = json.dumps(
        manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    manifest_sha = _sha256_bytes(manifest_bytes)
    archive = output_path / f"dds-{version}.zip"
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("release_manifest.json", manifest_bytes)
        for relative in sorted(files):
            zf.write(root / relative, arcname=relative)
    sha = _sha256_file(archive)
    checksum_path = Path(str(archive) + ".sha256")
    checksum_path.write_text(f"{sha}  {archive.name}\n", encoding="utf-8")
    manifest_path = Path(str(archive) + ".manifest.json")
    manifest_path.write_text(
        json.dumps(
            {
                "version": version,
                "archive": str(archive),
                "sha256": sha,
                "manifest_sha256": manifest_sha,
                "files": len(files),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "version": version,
        "archive": str(archive),
        "sha256": sha,
        "manifest_sha256": manifest_sha,
        "files": len(files),
    }


def _read_manifest(zf: zipfile.ZipFile) -> Manifest:
    try:
        raw = zf.read("release_manifest.json")
    except KeyError as exc:
        raise ReleaseError("В архиве нет release_manifest.json") from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ReleaseError("release_manifest.json повреждён") from exc
    if not isinstance(data, dict) or data.get("format") != 1:
        raise ReleaseError("Неподдерживаемый формат release_manifest.json")
    version = _safe_version(str(data.get("version") or ""))
    files = data.get("files")
    if not isinstance(files, dict) or not files:
        raise ReleaseError("release_manifest.json не содержит файлов")
    normalized: dict[str, dict[str, Any]] = {}
    for name, item in files.items():
        if not isinstance(name, str) or not isinstance(item, dict):
            raise ReleaseError("Некорректная запись manifest")
        if not name or name.startswith("/") or "\\" in name or ".." in Path(name).parts:
            raise ReleaseError(f"Небезопасный путь в manifest: {name}")
        sha = str(item.get("sha256") or "")
        if len(sha) != 64:
            raise ReleaseError(f"Некорректный sha256 для {name}")
        normalized[name] = {
            "sha256": sha,
            "size_bytes": int(item.get("size_bytes", 0)),
        }
    return Manifest(
        version=version,
        files=normalized,
        created_at=str(data.get("created_at") or ""),
        manifest_sha256=_sha256_bytes(raw),
    )


def verify_archive(archive: str | Path, expected_sha256: str = "") -> Manifest:
    """Проверяет checksum архива и каждый файл manifest."""
    archive_path = Path(archive)
    if not archive_path.is_file():
        raise ReleaseError(f"Архив не найден: {archive_path}")
    actual_sha = _sha256_file(archive_path)
    expected = expected_sha256.strip()
    if not expected:
        checksum_path = Path(str(archive_path) + ".sha256")
        if checksum_path.is_file():
            expected = checksum_path.read_text(encoding="utf-8").split()[0]
    if expected and expected != actual_sha:
        raise ReleaseError(
            f"SHA-256 архива не совпадает: ожидалось {expected}, получено {actual_sha}"
        )
    try:
        with zipfile.ZipFile(archive_path) as zf:
            manifest = _read_manifest(zf)
            infos = {info.filename: info for info in zf.infolist()}
            if set(infos) - set(manifest.files) - {"release_manifest.json"}:
                extra = sorted(set(infos) - set(manifest.files) - {"release_manifest.json"})
                raise ReleaseError("В архиве есть незаявленные файлы: " + ", ".join(extra))
            for name, item in manifest.files.items():
                info = infos.get(name)
                if info is None:
                    raise ReleaseError(f"В архиве отсутствует файл: {name}")
                if info.file_size != item["size_bytes"]:
                    raise ReleaseError(f"Размер файла не совпадает: {name}")
                if _sha256_bytes(zf.read(name)) != item["sha256"]:
                    raise ReleaseError(f"SHA-256 файла не совпадает: {name}")
    except zipfile.BadZipFile as exc:
        raise ReleaseError(f"Повреждённый zip-архив: {archive_path}") from exc
    return manifest


def _safe_extract(zf: zipfile.ZipFile, target: Path, manifest: Manifest) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name in manifest.files:
        destination = target / name
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(name) as src, destination.open("wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
        except OSError as exc:
            raise ReleaseError(f"Не удалось извлечь {name}: {exc}") from exc


def stage_release(
    archive: str | Path,
    releases_root: str | Path,
    *,
    expected_sha256: str = "",
) -> dict[str, Any]:
    """Распаковывает проверенный архив в releases/<version>."""
    manifest = verify_archive(archive, expected_sha256)
    root = Path(releases_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = root / manifest.version
    if target.exists():
        raise ReleaseError(f"Релиз уже установлен: {target}")
    staging = root / f".staging-{manifest.version}-{uuid.uuid4().hex[:8]}"
    try:
        with zipfile.ZipFile(archive) as zf:
            _safe_extract(zf, staging, manifest)
        staging.rename(target)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {
        "version": manifest.version,
        "release": str(target),
        "manifest_sha256": manifest.manifest_sha256,
        "files": len(manifest.files),
    }


def read_current(releases_root: str | Path) -> str:
    current = Path(releases_root).resolve() / "current"
    if not current.exists() and not current.is_symlink():
        return ""
    target = os.readlink(current) if current.is_symlink() else str(current)
    return Path(target).name


def switch_current(releases_root: str | Path, version: str) -> str:
    """Атомарно переключает releases/current на указанный релиз."""
    version = _safe_version(version)
    root = Path(releases_root).resolve()
    target = root / version
    if not target.is_dir():
        raise ReleaseError(f"Релиз не установлен: {target}")
    current = root / "current"
    temp = root / f".current-{uuid.uuid4().hex[:8]}"
    try:
        os.symlink(target, temp, target_is_directory=True)
        os.replace(temp, current)
    except (OSError, NotImplementedError) as exc:
        temp.unlink(missing_ok=True)
        raise ReleaseError(f"Не удалось переключить current: {exc}") from exc
    return str(current)


def list_releases(releases_root: str | Path) -> list[str]:
    root = Path(releases_root)
    if not root.is_dir():
        return []
    return sorted(
        path.name
        for path in root.iterdir()
        if path.is_dir() and not path.name.startswith(".") and path.name != "current"
    )
