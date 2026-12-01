"""Клиент локального render-сервиса через Unix socket."""

from __future__ import annotations

import asyncio
import json
import struct


async def render_via_unix_socket(
    socket_path: str,
    file_path: str,
    page_number: int,
    dpi: int,
    file_hash: str = "",
) -> bytes:
    """Запрашивает PNG у локального render-worker-а."""
    payload = json.dumps(
        {
            "path": file_path,
            "page": page_number,
            "dpi": dpi,
            "file_hash": file_hash,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    reader, writer = await asyncio.open_unix_connection(socket_path)
    try:
        writer.write(struct.pack("!I", len(payload)) + payload)
        await writer.drain()
        header = await reader.readexactly(4)
        size = struct.unpack("!I", header)[0]
        frame = await reader.readexactly(size)
        if frame.startswith(b"\x00"):
            raise RuntimeError(frame[1:].decode("utf-8", "replace"))
        if not frame.startswith(b"\x01"):
            raise RuntimeError("Некорректный ответ render-worker-а")
        return frame[1:]
    finally:
        writer.close()
        await writer.wait_closed()
