"""Composition root for the Phase A DWG extraction foundation.

No HTTP route or UI is registered here. Phase B/C can consume
``DwgComponents.extraction_service`` without re-creating the sidecar,
cache or hasher.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dds_core.application.dwg_asset_service import DwgAssetService
from dds_core.application.dwg_extraction_service import DwgExtractionService
from dds_core.application.dwg_scene_service import DwgSceneService
from dds_core.application.dwg_scene_viewport_cache import DwgSceneViewportCache
from dds_core.application.dwg_text_correlation_service import DwgTextCorrelationService
from dds_core.application.dwg_text_index_service import DwgTextIndexService
from dds_core.application.dwg_text_indexing_service import DwgTextIndexingService
from dds_core.application.plot_style_service import PlotStyleService
from dds_core.application.shx_text_service import ShxTextService
from dds_core.domain.dwg import DWG_EXTRACTOR_VERSION as EXTRACTOR_VERSION
from dds_core.domain.dwg import DwgLimits
from dds_core.domain.dwg_scene import DWG_SCENE_FORMAT_VERSION
from dds_core.infrastructure.acadctb import load as load_plot_style
from dds_core.infrastructure.dwg_asset_renderer import PdfAssetRenderer
from dds_core.infrastructure.file_dwg_artifact_cache import FileDwgArtifactCache
from dds_core.infrastructure.file_dwg_scene_cache import FileDwgSceneCache
from dds_core.infrastructure.file_hasher import FileHasher
from dds_core.infrastructure.shx_font_reader import ShxFontReader
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_dwg_text_repository import SqliteDwgTextRepository
from dds_core.infrastructure.sqlite_native_file_repository import SqliteNativeFileRepository
from dds_core.infrastructure.sqlite_page_text_source import SqlitePageTextSource
from dds_core.infrastructure.subprocess_dwg_extractor import SubprocessDwgExtractor
from dds_core.infrastructure.subprocess_dwg_mesh_extractor import SubprocessDwgMeshExtractor
from dds_core.infrastructure.subprocess_dwg_meta_extractor import SubprocessDwgMetaExtractor
from dds_core.infrastructure.subprocess_dwg_scene_extractor import SubprocessDwgSceneExtractor

_DEFAULT_TIMEOUT_SECONDS = 120
_DEFAULT_MAX_FILE_MB = 512
_DEFAULT_MAX_ENTITIES = 250_000


@dataclass(frozen=True)
class DwgRuntimeConfig:
    """Resolved operational settings for the DWG sidecar."""

    binary_path: str
    cache_directory: str
    limits: DwgLimits

    @classmethod
    def from_config(
        cls,
        config: dict[str, Any],
        db_path: str,
        environ: Mapping[str, str] | None = None,
    ) -> DwgRuntimeConfig:
        env = environ if environ is not None else os.environ
        raw = config.get("dwg") or {}
        if not isinstance(raw, dict):
            raw = {}
        binary = str(
            env.get("DDS_DWG_EXTRACTOR_BIN")
            or raw.get("extractor_bin")
            or "dds-dwg-extract"
        )
        cache = str(
            env.get("DDS_DWG_CACHE_DIR")
            or raw.get("cache_directory")
            or Path(db_path).expanduser().resolve().parent / "dwg-cache"
        )
        limits = DwgLimits(
            max_file_bytes=_positive_int(
                env.get("DDS_DWG_MAX_FILE_MB") or raw.get("max_file_mb"),
                _DEFAULT_MAX_FILE_MB,
            )
            * 1024
            * 1024,
            max_entities=_positive_int(
                env.get("DDS_DWG_MAX_ENTITIES") or raw.get("max_entities"),
                _DEFAULT_MAX_ENTITIES,
            ),
            timeout_seconds=_positive_int(
                env.get("DDS_DWG_TIMEOUT_SECONDS") or raw.get("timeout_seconds"),
                _DEFAULT_TIMEOUT_SECONDS,
            ),
        )
        return cls(binary_path=binary, cache_directory=cache, limits=limits)


@dataclass(frozen=True)
class DwgComponents:
    """Phase A objects; all downstream layers receive protocols."""

    config: DwgRuntimeConfig
    extractor: SubprocessDwgExtractor
    cache: FileDwgArtifactCache
    extraction_service: DwgExtractionService
    scene_extractor: SubprocessDwgSceneExtractor
    mesh_extractor: SubprocessDwgMeshExtractor
    meta_extractor: SubprocessDwgMetaExtractor
    scene_cache: FileDwgSceneCache
    scene_service: DwgSceneService
    asset_service: DwgAssetService
    plot_style_service: PlotStyleService
    text_indexing_service: DwgTextIndexingService | None = None


def _positive_int(raw: object, default: int) -> int:
    if raw is None or raw == "":
        return default
    try:
        value = int(str(raw))
    except ValueError as exc:
        raise ValueError(f"invalid DWG limit: {raw!r}") from exc
    if value <= 0:
        raise ValueError(f"DWG limit must be positive: {raw!r}")
    return value


def dwg_enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = environ if environ is not None else os.environ
    return env.get("DDS_DWG_ENABLED", "1") not in {"0", "false", "False", ""}


def dwg_text_indexing_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """DWG text extraction is opt-in; the pre-DWG-text behavior is default.

    Known-inactive DWG text subsystem (see
    docs/dead-code-known-inactive.md). Ask before deleting it during a
    dead-code cleanup.
    """
    env = environ if environ is not None else os.environ
    return env.get("DDS_DWG_TEXT_INDEXING", "0") not in {"0", "false", "False", ""}


def create_dwg_components(
    config: dict[str, Any],
    db_path: str,
    *,
    environ: Mapping[str, str] | None = None,
    db: SQLiteAdapter | None = None,
    rd_directory: str = "",
) -> DwgComponents | None:
    """Build the optional DWG stack; return None when explicitly disabled."""
    env = environ if environ is not None else os.environ
    if not dwg_enabled(env):
        return None
    runtime = DwgRuntimeConfig.from_config(config, db_path, env)
    extractor = SubprocessDwgExtractor(runtime.binary_path)
    cache = FileDwgArtifactCache(runtime.cache_directory)
    service = DwgExtractionService(
        extractor=extractor,
        cache=cache,
        hasher=FileHasher(),
        limits=runtime.limits,
    )
    scene_extractor = SubprocessDwgSceneExtractor(runtime.binary_path)
    mesh_extractor = SubprocessDwgMeshExtractor(runtime.binary_path)
    meta_extractor = SubprocessDwgMetaExtractor(runtime.binary_path)
    scene_cache = FileDwgSceneCache(
        runtime.cache_directory,
        variant=_scene_cache_variant(env),
    )
    try:
        scene_cache.prune(2048, max_bytes=512 * 1024 * 1024)
    except OSError:
        pass
    scene_service = DwgSceneService(
        extractor=scene_extractor,
        cache=scene_cache,
        hasher=FileHasher(),
        limits=runtime.limits,
        viewport_cache=DwgSceneViewportCache(),
        text_renderer=_build_shx_text_renderer(env),
    )
    text_indexing_service = None
    if db is not None and dwg_text_indexing_enabled(env):
        stored = SqlitePageTextSource(db)
        def _pending_documents(limit: int) -> list[str]:
            rows = db.execute(
                "SELECT n.doc_id FROM document_native_files n "
                "LEFT JOIN dwg_text_documents t ON t.doc_id = n.doc_id "
                "WHERE lower(n.extension) = '.dwg' "
                "AND (t.doc_id IS NULL OR t.extractor_version != ?) "
                "ORDER BY n.doc_id LIMIT ?",
                (EXTRACTOR_VERSION, limit),
            )
            return [str(row[0]) for row in rows]

        text_indexing_service = DwgTextIndexingService(
            extractor=service,
            correlator=DwgTextCorrelationService(stored),
            indexer=create_dwg_text_index_service(db),
            native_repository=SqliteNativeFileRepository(db),
            stored_text=stored,
            rd_directory=rd_directory,
            pending_documents=_pending_documents,
        )
    return DwgComponents(
        config=runtime,
        extractor=extractor,
        cache=cache,
        extraction_service=service,
        scene_extractor=scene_extractor,
        mesh_extractor=mesh_extractor,
        meta_extractor=meta_extractor,
        scene_cache=scene_cache,
        scene_service=scene_service,
        asset_service=DwgAssetService(PdfAssetRenderer()),
        plot_style_service=PlotStyleService(
            load_plot_style,
            env.get("DDS_PLOT_STYLE_FILE") or None,
        ),
        text_indexing_service=text_indexing_service,
    )


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _hash_font_dir(directory: Path) -> list[tuple[str, str]]:
    if not directory.is_dir():
        return []
    return [
        (path.name, _hash_file(path))
        for path in sorted(directory.iterdir())
        if path.suffix.lower() in {".shx", ".shp", ".lff"}
    ]


def _scene_cache_variant(env: Mapping[str, str]) -> str:
    """Hash scene-affecting configuration and file contents into the cache key."""
    font_dir = Path(env.get("DDS_SHX_FONT_DIR") or "dds_assets/fonts/shx")
    plot_path = Path(env["DDS_PLOT_STYLE_FILE"]) if env.get("DDS_PLOT_STYLE_FILE") else None
    payload = {
        "format": DWG_SCENE_FORMAT_VERSION,
        "max_entities": env.get("DDS_DWG_MAX_ENTITIES") or "",
        "plot_dpi": env.get("DDS_PLOT_DPI") or env.get("DDS_DWG_PLOT_DPI") or "",
        "xref_roots": env.get("DDS_DWG_XREF_ROOTS") or "",
        "xref_bind": env.get("DDS_DWG_XREF_BIND") or "",
        "shx_dir": str(font_dir),
        "shx_map": env.get("DDS_SHX_FONT_MAP") or "",
        "fonts": _hash_font_dir(font_dir),
        "plot_style": (
            [str(plot_path), _hash_file(plot_path)]
            if plot_path is not None and plot_path.is_file()
            else [str(plot_path)] if plot_path is not None else []
        ),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _build_shx_text_renderer(env: Mapping[str, str]) -> ShxTextService | None:
    """Build the optional SHX renderer for extractor text styles."""
    font_dir = Path(env.get("DDS_SHX_FONT_DIR") or "dds_assets/fonts/shx")
    available = ShxFontReader(font_dir).available()
    if not available:
        return None
    styles: dict[str, str] = {}
    aliases = {
        "iso3098": ("iso3098", "isocp", "iso"),
        "azomix": ("azomix",),
        "azomix_i": ("azomix_i",),
        "kst32b": ("kst32b", "kst"),
    }
    for filename in available:
        stem = Path(filename).stem.lower()
        for alias in aliases.get(stem, (stem,)):
            styles[alias] = filename
    raw_map = env.get("DDS_SHX_FONT_MAP")
    if raw_map:
        try:
            parsed = json.loads(raw_map)
            if isinstance(parsed, dict):
                styles.update({str(key): str(value) for key, value in parsed.items()})
        except json.JSONDecodeError:
            print("WARNING:  DDS_SHX_FONT_MAP is not valid JSON")
    return ShxTextService(ShxFontReader(font_dir), styles)


def create_dwg_text_index_service(db: SQLiteAdapter) -> DwgTextIndexService:
    """Build the Phase B text/correlation index service from the DDS DB."""
    return DwgTextIndexService(SqliteDwgTextRepository(db))
