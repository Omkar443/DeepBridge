"""Authenticated loopback control; never kill a process by a saved PID."""

import hmac
import json
import os
import secrets
import socket
import threading
from pathlib import Path


class ProjectLock:
    def __init__(self, path: Path):
        self.path = path
        self.handle = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.handle = self.path.open("a+b")
        if os.fstat(self.handle.fileno()).st_size == 0:
            self.handle.write(b"0")
            self.handle.flush()
        self.handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.handle.close()
            raise RuntimeError(
                "Another SeekBridge operation owns this project; use --status."
            ) from None
        return self

    def __exit__(self, *_args):
        if self.handle is not None:
            self.handle.close()


def rpc(
    path: Path,
    command: str = "ping",
    *,
    timeout: float = 2,
    expected_instance: str | None = None,
) -> dict | None:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict):
            return None
        if expected_instance is not None and record.get("instance") != expected_instance:
            return None
        with socket.create_connection(
            ("127.0.0.1", record["control_port"]), timeout=timeout
        ) as conn:
            conn.sendall(
                json.dumps({"token": record["token"], "command": command}).encode() + b"\n"
            )
            response = json.loads(conn.makefile("rb").readline(4096))
        if not isinstance(response, dict) or response.get("instance") != record["instance"]:
            return None
        return response
    except (OSError, ValueError, KeyError, TypeError):
        return None


class ControlServer:
    def __init__(self, path: Path, stop, api_url: str) -> None:
        self.path, self.stop, self.api_url = path, stop, api_url
        self.token, self.instance = secrets.token_hex(32), secrets.token_hex(16)
        self.closed = threading.Event()
        self.lock = ProjectLock(path.with_suffix(".lock"))
        self.socket = socket.socket()
        self.socket.bind(("127.0.0.1", 0))
        self.socket.listen(4)
        self.socket.settimeout(0.25)
        self.thread = threading.Thread(target=self.serve, name="seekbridge-control", daemon=True)

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self.lock.__enter__()
        except RuntimeError:
            self.socket.close()
            raise
        record = {
            "instance": self.instance,
            "token": self.token,
            "pid": os.getpid(),
            "control_port": self.socket.getsockname()[1],
            "api_url": self.api_url,
        }
        try:
            temporary = self.path.with_name(self.path.name + "." + self.instance)
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(record, handle)
            temporary.replace(self.path)
        except BaseException:
            self.socket.close()
            self.lock.__exit__()
            raise
        self.thread.start()
        return self

    def serve(self) -> None:
        while not self.closed.is_set():
            try:
                conn, _ = self.socket.accept()
            except (TimeoutError, OSError):
                continue
            with conn:
                conn.settimeout(2)
                try:
                    request = json.loads(conn.makefile("rb").readline(4096))
                    if not isinstance(request, dict):
                        continue
                    if not hmac.compare_digest(str(request.get("token", "")), self.token):
                        conn.sendall(b'{"error":"unauthorized"}\n')
                        continue
                    command = request.get("command")
                    if command == "stop":
                        self.stop()
                    elif command == "wait":
                        self.closed.wait(120)
                    elif command != "ping":
                        conn.sendall(b'{"error":"unknown_command"}\n')
                        continue
                    conn.sendall(
                        json.dumps(
                            {
                                "instance": self.instance,
                                "api_url": self.api_url,
                                "pid": os.getpid(),
                                "stopping": command == "stop",
                                "stopped": self.closed.is_set(),
                            }
                        ).encode()
                        + b"\n"
                    )
                except (OSError, ValueError, TypeError):
                    continue

    def __exit__(self, *_args):
        self.closed.set()
        self.socket.close()
        self.thread.join(timeout=3)
        try:
            record = json.loads(self.path.read_text(encoding="utf-8"))
            if record.get("instance") == self.instance:
                self.path.unlink()
        except (OSError, ValueError):
            pass
        self.lock.__exit__()
