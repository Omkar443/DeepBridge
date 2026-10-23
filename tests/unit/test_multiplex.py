import asyncio
import socket
import sys
from pathlib import Path
from types import SimpleNamespace

from app.cli.control import ControlServer, rpc
from app.cli.relay import multiplex_relay
from app.cli.tunnel import CLOSE, DATA, EOF, HEADER, OPEN

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "wsl_bridge.py"


async def test_peer_crash_preserves_listener_and_never_replays_submitted_bytes(
    tmp_path, monkeypatch
):
    import app.cli.relay as module

    state = tmp_path / "control.json"
    processes = []
    second_peer = asyncio.Event()
    ready = asyncio.Event()
    original = asyncio.create_subprocess_exec

    class ObservedControl(ControlServer):
        def __enter__(self):
            result = super().__enter__()
            ready.set()
            return result

    monkeypatch.setattr(module, "ControlServer", ObservedControl)

    async def spawn(*args, **kwargs):
        process = await original(*args, **kwargs)
        processes.append(process)
        if len(processes) == 2:
            second_peer.set()
        return process

    monkeypatch.setattr(module.asyncio, "create_subprocess_exec", spawn)
    received = []
    release = asyncio.Event()

    async def upstream(reader, writer):
        try:
            data = await reader.readexactly(4)
            received.append(data)
            writer.write(data)
            await writer.drain()
            if data == b"ONE!":
                await release.wait()
        finally:
            writer.close()

    server = await asyncio.start_server(upstream, "127.0.0.1", 0)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    args = SimpleNamespace(
        windows_python=sys.executable,
        peer_script=str(SCRIPT),
        target_port=server.sockets[0].getsockname()[1],
        listen_port=port,
    )
    relay = asyncio.create_task(multiplex_relay(args, state))
    writer = None
    try:
        await asyncio.wait_for(ready.wait(), 10)
        instance = (await asyncio.to_thread(rpc, state))["instance"]
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"ONE!")
        await writer.drain()
        assert await asyncio.wait_for(reader.readexactly(4), 10) == b"ONE!"
        processes[0].kill()  # Exact live owned child, not a saved PID.
        await processes[0].wait()
        assert await asyncio.wait_for(reader.read(), 10) == b""
        await asyncio.wait_for(second_peer.wait(), 10)
        assert (await asyncio.to_thread(rpc, state))["instance"] == instance
        next_reader, next_writer = await asyncio.open_connection("127.0.0.1", port)
        next_writer.write(b"TWO!")
        await next_writer.drain()
        assert await asyncio.wait_for(next_reader.readexactly(4), 10) == b"TWO!"
        next_writer.close()
        await next_writer.wait_closed()
        assert received == [b"ONE!", b"TWO!"]
    finally:
        release.set()
        if writer:
            writer.close()
            await writer.wait_closed()
        await asyncio.to_thread(rpc, state, "stop")
        await asyncio.wait_for(relay, 10)
        server.close()
        await server.wait_closed()


async def test_warm_peer_multiplexes_concurrent_binary_channels_and_reuses_process():
    release = asyncio.Event()

    async def echo(reader, writer):
        data = await reader.read()
        writer.write(data)
        await writer.drain()
        await release.wait()
        writer.write(b"FINAL")
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(echo, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(SCRIPT),
        "--mux-peer",
        str(port),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    async def send(channel, kind, payload=b""):
        process.stdin.write(HEADER.pack(channel, kind, len(payload)) + payload)
        await process.stdin.drain()

    async def frame():
        header = await asyncio.wait_for(process.stdout.readexactly(HEADER.size), 10)
        channel, kind, size = HEADER.unpack(header)
        return channel, kind, await process.stdout.readexactly(size)

    try:
        samples = {1: b"ONE\x00\xff", 2: "TWO中".encode()}
        for channel, payload in samples.items():
            await send(channel, OPEN)
            await send(channel, DATA, payload)
            await send(channel, EOF)
        received = {}
        for _ in samples:
            channel, kind, payload = await frame()
            assert kind == DATA
            received[channel] = payload
        assert received == samples
        assert not release.is_set()
        release.set()
        closed = set()
        tails = {1: bytearray(), 2: bytearray()}
        while len(closed) < 2:
            channel, kind, payload = await frame()
            if kind == CLOSE:
                closed.add(channel)
            else:
                tails[channel].extend(payload)
        assert all(bytes(value) == b"FINAL" for value in tails.values())
        assert process.returncode is None  # Multiple HTTP connections share one live helper.
        await send(3, OPEN)
        await send(3, DATA, b"THIRD")
        await send(3, EOF)
        result = bytearray()
        while True:
            channel, kind, payload = await frame()
            assert channel == 3
            if kind == CLOSE:
                break
            result.extend(payload)
        assert result == b"THIRDFINAL"
    finally:
        release.set()
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            process.kill()
            await process.wait()
        server.close()
        await server.wait_closed()
    assert process.returncode == 0


async def test_relay_forwards_two_connections_and_stops_owned_helper(tmp_path, monkeypatch):
    ready = asyncio.Event()
    state = tmp_path / "control.json"

    class ObservedControl(ControlServer):
        def __enter__(self):
            result = super().__enter__()
            ready.set()
            return result

    monkeypatch.setattr("app.cli.relay.ControlServer", ObservedControl)

    async def echo(reader, writer):
        data = await reader.readexactly(4)
        writer.write(data * 65536)  # Burst exceeds all per-channel queues combined.
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(echo, "127.0.0.1", 0)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    args = SimpleNamespace(
        windows_python=sys.executable,
        peer_script=str(SCRIPT),
        target_port=server.sockets[0].getsockname()[1],
        listen_port=port,
    )
    relay = asyncio.create_task(multiplex_relay(args, state))

    async def request(payload):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            writer.write(payload)
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(4 * 65536), 10) == payload * 65536
            assert await asyncio.wait_for(reader.read(), 10) == b""
        finally:
            writer.close()
            await writer.wait_closed()

    try:
        await asyncio.wait_for(ready.wait(), 10)
        await asyncio.gather(request(b"A\x00\xffB"), request(b"CDEF"))
    finally:
        assert await asyncio.to_thread(rpc, state, "stop")
        await asyncio.wait_for(relay, 10)
        server.close()
        await server.wait_closed()
    assert not state.exists()
