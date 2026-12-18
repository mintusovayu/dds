"""Frontend bundle manifest and source ownership checks."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS_DIR = ROOT / "dds_web" / "static" / "js"
EXTERNAL_SOURCES = {
    "dwg_scene_worker.js",  # Web Worker, loaded by URL
    "supervisor.js",  # separate maintenance page
    "theme_manager.js",  # loaded in base.html before main.html
    "vendor/pdfjs/6.5.438/wasm/jbig2_nowasm_fallback.js",  # PDF.js wasm fallback
    "vendor/pdfjs/6.5.438/wasm/openjpeg_nowasm_fallback.js",  # PDF.js wasm fallback
    "vendor/pdfjs/6.5.438/wasm/quickjs-eval.js",  # PDF.js wasm support
}


def _manifest() -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    script = ROOT / "tools" / "build_frontend_bundle.py"
    spec = importlib.util.spec_from_file_location("_dds_bundle_manifest", script)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return (
        tuple(module.CORE_FILES),
        tuple(module.SETTINGS_FILES),
        tuple(module.APP_FILES),
    )


def test_every_frontend_source_has_a_bundle_or_explicit_external_owner() -> None:
    core, settings, app = _manifest()
    listed = {Path(name).as_posix() for name in set(core) | set(settings) | set(app)}
    sources = {
        path.relative_to(JS_DIR).as_posix()
        for path in JS_DIR.rglob("*.js")
        if ".bundle." not in path.name
    }
    assert listed <= sources, f"manifest references missing files: {sorted(listed - sources)}"
    assert sources - listed == EXTERNAL_SOURCES, "unowned frontend sources: " + str(
        sorted(sources - listed - EXTERNAL_SOURCES)
    )


def test_frontend_sources_are_bundled_once() -> None:
    core, settings, app = _manifest()
    all_files = core + settings + app
    assert len(all_files) == len(set(all_files)), "source appears in more than one bundle"
    assert not (set(core) & set(settings))
    assert not (set(core) & set(app))
    assert not (set(settings) & set(app))


def test_external_frontend_sources_are_loaded_by_templates() -> None:
    base = (ROOT / "dds_web" / "templates" / "base.html").read_text(encoding="utf-8")
    main = (ROOT / "dds_web" / "templates" / "main.html").read_text(encoding="utf-8")
    supervisor = (ROOT / "dds_web" / "templates" / "supervisor_maintenance.html").read_text(
        encoding="utf-8"
    )
    worker = (JS_DIR / "dwg_viewer.js").read_text(encoding="utf-8")
    assert "theme_manager.js" in base
    assert "dwg_scene_worker.js" in worker
    assert "supervisor.js" in supervisor
    assert main.count("dds-core.bundle.js") == 1


def test_javascript_sources_have_no_debugger_statements() -> None:
    node = shutil.which("node")
    if node is None:
        raise AssertionError("node is required for frontend contracts")
    for path in JS_DIR.glob("*.js"):
        if ".bundle." in path.name:
            continue
        result = subprocess.run(
            [node, "--check", str(path)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        assert result.returncode == 0, f"{path.name}: {result.stderr}"
        assert "debugger;" not in path.read_text(encoding="utf-8"), path.name


def test_no_duplicate_global_facade_exports() -> None:
    """Modules own their global facade; document.js only aliases them."""
    document = (JS_DIR / "document.js").read_text(encoding="utf-8")
    assert "window.DocumentUtils =" not in document
    assert "window.ViewModeManager =" not in document
    utils = (JS_DIR / "document_utils.js").read_text(encoding="utf-8")
    mode = (JS_DIR / "document_view_mode.js").read_text(encoding="utf-8")
    assert "window.DocumentUtils =" in utils
    assert "window.ViewModeManager =" in mode
