"""Unix-socket render protocol."""

from __future__ import annotations

import asyncio
import json
import struct
import threading

from dds_core.application.unix_render_client import render_via_unix_socket


def _run(coro):
    box: dict[str, object] = {}

    def runner() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as exc:
            box["error"] = exc

    thread = threading.Thread(target=runner)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box.get("value")


def test_render_client_over_unix_socket(tmp_path) -> None:
    async def scenario() -> bytes:
        socket_path = str(tmp_path / "render.sock")

        async def handle(reader, writer):
            size = struct.unpack("!I", await reader.readexactly(4))[0]
            request = json.loads((await reader.readexactly(size)).decode())
            assert request == {"path": "/tmp/a.pdf", "page": 2, "dpi": 150, "file_hash": ""}
            frame = b"\x01PNG"
            writer.write(struct.pack("!I", len(frame)) + frame)
            await writer.drain()
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_unix_server(handle, path=socket_path)
        try:
            return await render_via_unix_socket(socket_path, "/tmp/a.pdf", 2, 150)
        finally:
            server.close()
            await server.wait_closed()

    assert _run(scenario()) == b"PNG"


def test_render_client_times_out_on_hung_worker(tmp_path) -> None:
    async def scenario() -> None:
        socket_path = str(tmp_path / "hang.sock")

        async def handle(reader, writer):
            await reader.readexactly(4)
            await asyncio.sleep(0.2)
            writer.close()

        server = await asyncio.start_unix_server(handle, path=socket_path)
        try:
            try:
                await render_via_unix_socket(
                    socket_path, "/tmp/a.pdf", 0, 72, timeout=0.05
                )
            except TimeoutError:
                return
            raise AssertionError("timeout was not enforced")
        finally:
            server.close()
            await server.wait_closed()

    _run(scenario())


def test_render_client_rejects_oversized_frame(tmp_path) -> None:
    async def scenario() -> None:
        socket_path = str(tmp_path / "oversize.sock")

        async def handle(reader, writer):
            await reader.readexactly(4)
            writer.write(struct.pack("!I", 64 * 1024 * 1024 + 1))
            await writer.drain()
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_unix_server(handle, path=socket_path)
        try:
            try:
                await render_via_unix_socket(socket_path, "/tmp/a.pdf", 0, 72)
            except RuntimeError as exc:
                assert "размер" in str(exc)
                return
            raise AssertionError("oversized frame was accepted")
        finally:
            server.close()
            await server.wait_closed()

    _run(scenario())
