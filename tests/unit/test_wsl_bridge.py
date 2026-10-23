import asyncio
import socket
import sys
import threading
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "wsl_bridge.py"


@pytest.mark.asyncio
async def test_peer_preserves_binary_and_flushes_before_response_finishes():
    request = b"POST /example HTTP/1.1\r\n\r\n\x00\xff\xe4\xb8\xad"
    first = b"HTTP/1.1 200 OK\r\n\r\ndata: \xe4\xb8\xad\n\n"
    last = b"data: [DONE]\n\n"
    release = threading.Event()
    failures = []
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(10)

    def serve():
        try:
            with listener.accept()[0] as conn:
                conn.settimeout(10)
                received = bytearray()
                while block := conn.recv(4096):
                    received.extend(block)
                assert bytes(received) == request
                conn.sendall(first)
                assert release.wait(10)
                conn.sendall(last)
        except BaseException as exc:
            failures.append(exc)
        finally:
            listener.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(SCRIPT),
        "--peer",
        str(listener.getsockname()[1]),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        process.stdin.write(request)
        await process.stdin.drain()
        process.stdin.close()
        assert await asyncio.wait_for(process.stdout.readexactly(len(first)), 10) == first
        assert not release.is_set()  # First content arrives while the response is unfinished.
        release.set()
        assert await asyncio.wait_for(process.stdout.read(), 10) == last
        assert await asyncio.wait_for(process.wait(), 10) == 0
    finally:
        release.set()
        if process.returncode is None:
            process.kill()
            await process.wait()
        await asyncio.to_thread(thread.join, 10)
    assert not failures
