"""Клиент локального render-сервиса через Unix socket."""

from __future__ import annotations

import asyncio
import json
import struct

from ..domain import config as core_config

_MAX_FRAME_BYTES = 64 * 1024 * 1024


async def render_via_unix_socket(
    socket_path: str,
    file_path: str,
    page_number: int,
    dpi: int,
    file_hash: str = "",
    *,
    timeout: float | None = None,
) -> bytes:
    """Запрашивает PNG у локального render-worker-а.

    The whole request/response exchange is bounded by a deadline and a
    frame-size cap; a hung or malicious worker must not pin an API request.
    """
    payload = json.dumps(
        {
            "path": file_path,
            "page": page_number,
            "dpi": dpi,
            "file_hash": file_hash,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    async def _exchange() -> bytes:
        reader, writer = await asyncio.open_unix_connection(socket_path)
        try:
            writer.write(struct.pack("!I", len(payload)) + payload)
            await writer.drain()
            header = await reader.readexactly(4)
            size = struct.unpack("!I", header)[0]
            if size <= 0 or size > _MAX_FRAME_BYTES:
                raise RuntimeError("Некорректный размер ответа render-worker-а")
            frame = await reader.readexactly(size)
            if frame.startswith(b"\x00"):
                raise RuntimeError(frame[1:].decode("utf-8", "replace"))
            if not frame.startswith(b"\x01"):
                raise RuntimeError("Некорректный ответ render-worker-а")
            return frame[1:]
        finally:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
            except (TimeoutError, OSError):
                pass

    limit = (
        timeout if timeout is not None else core_config.OPERATION_TIMEOUTS.get("render.page", 30.0)
    )
    return await asyncio.wait_for(_exchange(), timeout=limit)
