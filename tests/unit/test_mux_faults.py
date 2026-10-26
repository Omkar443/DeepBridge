"""Fault boundaries for the physical bridge and its independent channel owners."""

import asyncio
import os
import socket
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.cli.control import ControlServer, rpc
from app.cli.relay import multiplex_relay
from app.cli.tunnel import BLOCK, CLOSE, CREDIT, DATA, EOF, HEADER, OPEN, OPEN_WINDOWED


async def send(process, channel, kind, data=b""):
    process.stdin.write(HEADER.pack(channel, kind, len(data)) + data)
    await process.stdin.drain()


async def frame(process):
    header = await asyncio.wait_for(process.stdout.readexactly(HEADER.size), 5)
    channel, kind, size = HEADER.unpack(header)
    return channel, kind, await process.stdout.readexactly(size)


async def stop(process):
    if process.returncode is None:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            process.kill()
            await process.communicate()


@pytest.mark.parametrize("finish", ["cancel", "timeout"])
async def test_blocked_upload_does_not_block_other_open_data_or_close(tmp_path, finish):
    # Inject one blocked network socket, keeping the actual framed OS pipes and
    # concurrent peer dispatcher. Cancellation closes the blocked socket; the
    # other variant raises its configured write timeout.
    script = tmp_path / "peer.py"
    marker = tmp_path / "blocked"
    script.write_text(
        """
import queue, socket, sys, threading
from pathlib import Path
from app.cli import tunnel
tunnel.STALL_SECONDS = 1
counter = 0
class Connection:
    def __init__(self, number):
        self.number = number
        self.closed = threading.Event()
        self.data = queue.Queue()
    def settimeout(self, value): pass
    def sendall(self, data):
        if self.number == 1:
            Path(sys.argv[1]).touch()
            if sys.argv[2] == 'timeout':
                self.closed.wait(1)
                raise TimeoutError('injected upstream write timeout')
            self.closed.wait()
            raise OSError('socket closed during blocked write')
        self.data.put(data)
    def recv(self, size):
        while not self.closed.is_set():
            try: return self.data.get(timeout=.05)
            except queue.Empty: pass
        return b''
    def shutdown(self, how):
        if how == socket.SHUT_WR: self.data.put(b'')
        else: self.close()
    def close(self): self.closed.set()
def connect(*args, **kwargs):
    global counter
    counter += 1
    return Connection(counter)
tunnel.socket.create_connection = connect
tunnel.multiplex_peer(1)
""",
        encoding="utf-8",
    )
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(script),
        str(marker),
        finish,
        env={**os.environ, "PYTHONPATH": str(Path.cwd())},
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        await send(process, 1, OPEN_WINDOWED)
        assert (await frame(process)) == (1, CREDIT, b"\x04")
        await send(process, 1, DATA, b"blocked")
        async with asyncio.timeout(3):
            while not marker.exists():  # noqa: ASYNC110 - cross-process file signal
                await asyncio.sleep(0.01)
        await send(process, 2, OPEN_WINDOWED)
        await send(process, 2, DATA, b"independent")
        await send(process, 2, EOF)
        result, closed = bytearray(), set()
        while 2 not in closed:
            channel, kind, data = await frame(process)
            if kind == DATA and channel == 2:
                result.extend(data)
            elif kind == CLOSE:
                closed.add(channel)
        assert result == b"independent"
        assert 1 not in closed  # Its blocked writer has not gated channel 2.
        if finish == "cancel":
            await send(process, 1, CLOSE)
        else:
            while 1 not in closed:
                channel, kind, _ = await frame(process)
                if kind == CLOSE:
                    closed.add(channel)
        await send(process, 3, OPEN)
        await send(process, 3, DATA, b"after-fault")
        await send(process, 3, EOF)
        result = bytearray()
        while True:
            channel, kind, data = await frame(process)
            if channel != 3:
                continue
            if kind == CLOSE:
                break
            assert kind == DATA
            result.extend(data)
        assert result == b"after-fault" and process.returncode is None
    finally:
        await stop(process)
    assert process.returncode == 0


async def test_windowed_relay_preserves_large_binary_upload_and_remote_close(tmp_path, monkeypatch):
    ready, drained = asyncio.Event(), asyncio.Event()
    state = tmp_path / "relay.json"
    handlers = set()

    class ObservedControl(ControlServer):
        def __enter__(self):
            value = super().__enter__()
            ready.set()
            return value

    monkeypatch.setattr("app.cli.relay.ControlServer", ObservedControl)

    async def upstream(reader, writer):
        task = asyncio.current_task()
        handlers.add(task)
        try:
            size = int.from_bytes(await reader.readexactly(4), "big")
            data = await reader.readexactly(size)
            writer.write(data)
            await writer.drain()
            # Deliberately close before the client half-closes its upload.
        finally:
            writer.close()
            await writer.wait_closed()
            handlers.discard(task)
            drained.set()

    server = await asyncio.start_server(upstream, "127.0.0.1", 0)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    args = SimpleNamespace(
        windows_python=sys.executable,
        peer_script=str(Path.cwd() / "scripts/wsl_bridge.py"),
        target_port=server.sockets[0].getsockname()[1],
        listen_port=port,
    )
    relay = asyncio.create_task(multiplex_relay(args, state))
    writer = None
    try:
        await asyncio.wait_for(ready.wait(), 10)
        sample = bytes(range(256)) * (4 * BLOCK // 256 + 3)
        sample *= 24  # More than 3 MiB, far larger than the channel window.
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(len(sample).to_bytes(4, "big") + sample)
        await writer.drain()
        assert await asyncio.wait_for(reader.readexactly(len(sample)), 15) == sample
        assert await asyncio.wait_for(reader.read(), 5) == b""
        await asyncio.wait_for(drained.wait(), 5)
        assert not handlers
        # A new connection still uses the same running relay after remote close.
        other, outgoing = await asyncio.open_connection("127.0.0.1", port)
        outgoing.write(b"\x00\x00\x00\x04NEXT")
        await outgoing.drain()
        assert await asyncio.wait_for(other.read(), 5) == b"NEXT"
        outgoing.close()
        await outgoing.wait_closed()
    finally:
        if writer:
            writer.close()
            await writer.wait_closed()
        await asyncio.to_thread(rpc, state, "stop")
        await asyncio.wait_for(relay, 10)
        server.close()
        await server.wait_closed()
        await asyncio.gather(*handlers, return_exceptions=True)


async def test_physical_output_pipe_stall_terminates_peer_within_deadline():
    handlers = set()

    async def upstream(reader, writer):
        task = asyncio.current_task()
        handlers.add(task)
        try:
            await reader.read()
            writer.write(b"x" * (8 * 1024 * 1024))
            await writer.drain()
        except (OSError, ConnectionError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
            handlers.discard(task)

    server = await asyncio.start_server(upstream, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        f"from app.cli import tunnel; tunnel.STALL_SECONDS=.2; tunnel.multiplex_peer({port})",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        await send(process, 1, OPEN)
        await send(process, 1, EOF)
        # Leave stdout unread, including its bounded asyncio buffer. The peer
        # must detect a blocked physical write even while stdin remains open.
        async with asyncio.timeout(6):
            while process.returncode is None:  # noqa: ASYNC110 - leave physical pipe unread
                await asyncio.sleep(0.05)
        await process.communicate()
        assert process.returncode != 0
    finally:
        await stop(process)
        server.close()
        await server.wait_closed()
        for task in handlers.copy():
            task.cancel()
        await asyncio.gather(*handlers, return_exceptions=True)
