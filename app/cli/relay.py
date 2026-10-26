"""Linux loopback frontend, with bounded queues and one warm Windows bridge."""

import asyncio
import json
from contextlib import suppress

from app.cli.control import ControlServer
from app.cli.tunnel import BLOCK, CAPACITY, CLOSE, CREDIT, DATA, EOF, HEADER, OPEN_WINDOWED, WINDOW


async def peer_session(args, stopping, publish) -> None:
    process = await asyncio.create_subprocess_exec(
        args.windows_python,
        args.peer_script,
        "--mux-peer",
        str(args.target_port),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    channels, clients = {}, set()
    write_lock = asyncio.Lock()
    counter = 0
    failed = asyncio.Event()

    async def emit(channel, kind, payload=b""):
        async with write_lock:
            process.stdin.write(HEADER.pack(channel, kind, len(payload)) + payload)
            await asyncio.wait_for(process.stdin.drain(), 10)

    async def frames():
        try:
            while True:
                header = await process.stdout.readexactly(HEADER.size)
                channel, kind, size = HEADER.unpack(header)
                if size > BLOCK or kind not in {DATA, CLOSE, CREDIT}:
                    raise RuntimeError("Invalid bridge response")
                data = await process.stdout.readexactly(size)
                if channel not in channels:
                    continue
                queue, writer, credits = channels[channel]
                if kind == CREDIT:
                    if len(data) != 1 or not 1 <= data[0] <= WINDOW:
                        raise RuntimeError("Invalid upload credit")
                    for _ in range(data[0]):
                        if credits.full():
                            raise RuntimeError("Excess upload credit")
                        credits.put_nowait(None)
                    continue
                try:
                    # Backpressure yields to consumers during bursts; never drop a healthy stream.
                    # A stalled client has a bounded budget before its channel is disconnected.
                    await asyncio.wait_for(queue.put(data if kind == DATA else None), 2)
                except TimeoutError:
                    writer.close()
                    channels.pop(channel, None)
                    await emit(channel, CLOSE)
                    while not queue.empty():
                        queue.get_nowait()
                    queue.put_nowait(None)
        except (OSError, asyncio.IncompleteReadError, RuntimeError, TimeoutError) as exc:
            if not stopping.is_set():
                print(
                    json.dumps(
                        {
                            "event": "bridge_peer_disconnected",
                            "error_type": type(exc).__name__,
                            "active_channels": len(channels),
                        }
                    ),
                    flush=True,
                )
            failed.set()

    async def connected(reader, writer):
        nonlocal counter
        task = asyncio.current_task()
        if len(channels) >= CAPACITY:
            writer.close()
            return
        clients.add(task)
        counter = counter % 0xFFFFFFFF + 1
        channel = counter
        queue = asyncio.Queue(maxsize=4)
        credits = asyncio.Queue(maxsize=WINDOW)
        channels[channel] = queue, writer, credits
        try:
            await emit(channel, OPEN_WINDOWED)

            async def upload():
                while True:
                    await credits.get()
                    data = await reader.read(BLOCK)
                    if not data:
                        break
                    await emit(channel, DATA, data)
                await emit(channel, EOF)

            async def download():
                try:
                    while (data := await queue.get()) is not None:
                        writer.write(data)
                        await asyncio.wait_for(writer.drain(), 30)
                finally:
                    writer.close()
                    # A remote close must also stop an upload waiting for credit.
                    # TaskGroup does not cancel siblings on normal completion.
                    uploading.cancel()

            async with asyncio.TaskGroup() as group:
                uploading = group.create_task(upload())
                group.create_task(download())
        except (OSError, ExceptionGroup, TimeoutError):
            pass
        finally:
            channels.pop(channel, None)
            with suppress(OSError, TimeoutError):
                await emit(channel, CLOSE)
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()
            clients.discard(task)

    task = asyncio.create_task(frames(), name="bridge-frames")
    try:
        publish(connected)
        waiting = [asyncio.create_task(stopping.wait()), asyncio.create_task(failed.wait())]
        try:
            await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for pending in waiting:
                pending.cancel()
            await asyncio.gather(*waiting, return_exceptions=True)
    finally:
        publish(None)
        # Failed streams close explicitly. Never move their bytes to a new peer:
        # upstream submission may have happened, so replay would duplicate work.
        for client in clients.copy():
            client.cancel()
        await asyncio.gather(*clients, return_exceptions=True)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        with suppress(OSError):
            process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            with suppress(ProcessLookupError):
                process.terminate()
            await process.wait()


async def multiplex_relay(args, state) -> None:
    """Keep the listener/control endpoint alive when its warm peer disconnects."""
    stopping = asyncio.Event()
    handler = None
    clients = set()
    initialized = asyncio.Event()

    def publish(value):
        nonlocal handler
        handler = value
        if value is not None:
            initialized.set()

    async def connected(reader, writer):
        current = handler
        if current is not None:
            return await current(reader, writer)
        # Consume a bounded ordinary HTTP request before closing its connection.
        # Closing with an unread large body can turn a useful 503 into a TCP reset.
        try:
            async with asyncio.timeout(3):
                headers = await reader.readuntil(b"\r\n\r\n")
                length = 0
                for line in headers.split(b"\r\n")[1:]:
                    name, separator, value = line.partition(b":")
                    if separator and name.lower() == b"content-length":
                        length = int(value.strip())
                if not 0 <= length <= 2 * 1024 * 1024:
                    raise ValueError("Body outside relay admission bound")
                remaining = length
                while remaining:
                    data = await reader.read(min(remaining, BLOCK))
                    if not data:
                        break
                    remaining -= len(data)
        except (
            OSError,
            ValueError,
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
            TimeoutError,
        ):
            pass
        payload = json.dumps(
            {
                "error": {
                    "type": "relay_reconnecting",
                    "code": "relay_reconnecting",
                    "message": "WSL relay is reconnecting; no request was submitted.",
                }
            }
        ).encode()
        writer.write(
            b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\n"
            b"Content-Type: application/json\r\nContent-Length: "
            + str(len(payload)).encode()
            + b"\r\n\r\n"
            + payload
        )
        try:
            await asyncio.wait_for(writer.drain(), 3)
        finally:
            writer.close()

    async def tracked(reader, writer):
        task = asyncio.current_task()
        clients.add(task)
        try:
            await connected(reader, writer)
        finally:
            clients.discard(task)

    async def supervise():
        delay = 0.25
        while not stopping.is_set():
            started = asyncio.get_running_loop().time()
            try:
                await peer_session(args, stopping, publish)
                if asyncio.get_running_loop().time() - started > 10:
                    delay = 0.25
            except OSError as exc:
                print(
                    json.dumps(
                        {"event": "bridge_peer_start_failed", "error_type": type(exc).__name__}
                    ),
                    flush=True,
                )
            if not stopping.is_set():
                print(json.dumps({"event": "bridge_peer_reconnecting"}), flush=True)
                try:
                    await asyncio.wait_for(stopping.wait(), delay)
                except TimeoutError:
                    delay = min(delay * 2, 8)

    server = await asyncio.start_server(tracked, "127.0.0.1", args.listen_port)
    loop = asyncio.get_running_loop()
    task = asyncio.create_task(supervise(), name="bridge-peer-supervisor")
    try:
        with suppress(TimeoutError):
            await asyncio.wait_for(initialized.wait(), 20)
        with ControlServer(
            state,
            lambda: loop.call_soon_threadsafe(stopping.set),
            f"http://127.0.0.1:{args.listen_port}",
        ):
            print(
                json.dumps(
                    {
                        "ready": True,
                        "url": f"http://127.0.0.1:{args.listen_port}/v1",
                        "bridge": "multiplexed",
                    }
                ),
                flush=True,
            )
            async with server:
                await stopping.wait()
    finally:
        stopping.set()
        await task
        for client in clients.copy():
            client.cancel()
        await asyncio.gather(*clients, return_exceptions=True)
