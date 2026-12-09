"""Локальный render-процесс через Unix socket."""

from __future__ import annotations

import argparse
import asyncio
import json
import struct

from dds_core.domain import config as core_config
from dds_core.infrastructure.disk_render_cache import DiskRenderCache
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor


async def _handle(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    semaphore: asyncio.Semaphore,
    cache: DiskRenderCache,
) -> None:
    try:
        header = await reader.readexactly(4)
        size = struct.unpack("!I", header)[0]
        request = json.loads((await reader.readexactly(size)).decode("utf-8"))
        file_hash = str(request.get("file_hash") or "")
        page = int(request["page"])
        dpi = int(request["dpi"])
        key = f"{file_hash or request['path']}:{page}:{dpi}"
        async with semaphore:
            data = await asyncio.to_thread(
                cache.get_or_build,
                key,
                lambda: _render(str(request["path"]), page, dpi),
            )
        frame = b"\x01" + data
    except Exception as exc:
        frame = b"\x00" + str(exc).encode("utf-8", "replace")
    try:
        writer.write(struct.pack("!I", len(frame)) + frame)
        await writer.drain()
    finally:
        writer.close()
        await writer.wait_closed()


def _render(path: str, page: int, dpi: int) -> bytes:
    extractor = PyMuPDFTextExtractor()
    document = extractor.open_document(path)
    try:
        return document.render_page(page, dpi)
    finally:
        document.close()


async def _cleanup_loop(cache: DiskRenderCache, interval: float) -> None:
    """Periodically enforce render-cache TTL and byte budget."""
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(cache.cleanup)
        except Exception:
            continue


async def _serve(
    socket_path: str,
    cache_dir: str,
    cache_max_bytes: int,
) -> None:
    semaphore = asyncio.Semaphore(core_config.RENDER_MAX_CONCURRENCY)
    cache = DiskRenderCache(cache_dir, cache_max_bytes)
    server = await asyncio.start_unix_server(
        lambda r, w: _handle(r, w, semaphore, cache),
        path=socket_path,
    )
    cleanup_task = asyncio.create_task(_cleanup_loop(cache, 3600.0))
    print(f"INFO:     render-worker слушает {socket_path}")
    try:
        async with server:
            await server.serve_forever()
    finally:
        cleanup_task.cancel()
        try:
            await cleanup_task
        except asyncio.CancelledError:
            pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--socket", default="/run/dds/render.sock")
    parser.add_argument("--cache-dir", default="render-cache")
    parser.add_argument(
        "--cache-max-bytes",
        type=int,
        default=core_config.RENDER_DISK_CACHE_MAX_BYTES,
    )
    args = parser.parse_args()
    asyncio.run(_serve(args.socket, args.cache_dir, args.cache_max_bytes))


if __name__ == "__main__":
    main()
