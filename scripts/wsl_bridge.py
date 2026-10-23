"""Binary HTTP relay through WSL interop. No firewall change, HTTP rewrite or secret logging."""

import argparse
import asyncio
import json
import socket
import sys
import threading
from contextlib import suppress
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cli.control import ControlServer, rpc

STATE = Path(__file__).resolve().parents[1] / ".data" / "seekbridge-wsl-runtime.json"


def peer(port: int) -> None:
    with socket.create_connection(("127.0.0.1", port), timeout=10) as target:
        target.settimeout(None)

        def upload():
            try:
                while data := sys.stdin.buffer.read1(32768):
                    target.sendall(data)
                with suppress(OSError):
                    target.shutdown(socket.SHUT_WR)
            except (OSError, ValueError):
                pass

        threading.Thread(target=upload, daemon=True).start()
        while data := target.recv(32768):
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()


async def relay(args) -> None:
    stopping = asyncio.Event()
    loop = asyncio.get_running_loop()
    clients: set[asyncio.Task] = set()
    capacity = asyncio.Semaphore(16)

    async def connected(reader, writer):
        task = asyncio.current_task()
        clients.add(task)
        process = None
        try:
            if len(clients) > 64:
                return
            async with capacity:
                process = await asyncio.create_subprocess_exec(
                    args.windows_python,
                    args.peer_script,
                    "--peer",
                    str(args.target_port),
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )

                async def upload():
                    try:
                        while data := await reader.read(32768):
                            process.stdin.write(data)
                            await process.stdin.drain()
                    finally:
                        process.stdin.close()

                async def download():
                    try:
                        while data := await process.stdout.read(32768):
                            writer.write(data)
                            await writer.drain()
                    finally:
                        writer.close()

                async with asyncio.TaskGroup() as group:
                    group.create_task(upload())
                    group.create_task(download())
        except (OSError, ExceptionGroup):
            pass
        finally:
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()
            if process and process.returncode is None:
                with suppress(ProcessLookupError):
                    process.terminate()
                try:
                    await asyncio.wait_for(process.wait(), 3)
                except TimeoutError:
                    with suppress(ProcessLookupError):
                        process.kill()
                    await process.wait()
            clients.discard(task)

    server = await asyncio.start_server(connected, "127.0.0.1", args.listen_port)
    with ControlServer(
        STATE,
        lambda: loop.call_soon_threadsafe(stopping.set),
        f"http://127.0.0.1:{args.listen_port}",
    ):
        print(
            json.dumps({"ready": True, "url": f"http://127.0.0.1:{args.listen_port}/v1"}),
            flush=True,
        )
        async with server:
            await stopping.wait()
        for task in clients.copy():
            task.cancel()
        await asyncio.gather(*clients, return_exceptions=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--peer", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--mux-peer", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--multiplex", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--windows-python")
    parser.add_argument("--peer-script")
    parser.add_argument("--target-port", type=int, default=8001)
    parser.add_argument("--listen-port", type=int, default=8002)
    args = parser.parse_args()
    if any(
        not 1 <= port <= 65535
        for port in [args.target_port, args.listen_port, args.peer or 1, args.mux_peer or 1]
    ):
        parser.error("Port must be between 1 and 65535")
    try:
        if args.stop:
            return 0 if rpc(STATE, "stop") else 1
        if args.mux_peer:
            from app.cli.tunnel import multiplex_peer

            multiplex_peer(args.mux_peer)
        elif args.peer:
            peer(args.peer)
        else:
            if not args.windows_python or not args.peer_script:
                parser.error("Relay requires --windows-python and --peer-script")
            if args.multiplex:
                from app.cli.relay import multiplex_relay

                asyncio.run(multiplex_relay(args, STATE))
            else:
                asyncio.run(relay(args))
        return 0
    except (OSError, RuntimeError) as exc:
        print(
            f"WSL relay failed ({type(exc).__name__}); check its port and Windows Python.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
