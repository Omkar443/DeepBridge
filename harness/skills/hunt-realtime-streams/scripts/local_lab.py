"""Loopback-only SSE authorization fixture using synthetic tokens and canaries."""

import threading
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        tenant = self.path.strip("/")
        token = self.headers.get("Authorization")
        cursor = self.headers.get("Last-Event-ID", "")
        if (
            tenant not in {"a", "b"}
            or token != "Bearer token-" + tenant
            or tenant not in self.server.allowed
        ):
            self.send_error(403)
            return
        position = 0
        if cursor:
            try:
                cursor_tenant, sequence = cursor.split(":", 1)
                position = int(sequence)
            except ValueError:
                self.send_error(400)
                return
            if cursor_tenant != tenant or not 0 <= position <= 1:
                self.send_error(403)
                return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(
                f"id: {tenant}:{position + 1}\nevent: update\ndata: {tenant}-canary-1\n\n".encode()
            )
            self.wfile.flush()
            if not self.server.release.wait(timeout=4):
                return
            if self.server.vulnerable or tenant in self.server.allowed:
                frame = f"id: {tenant}:{position + 2}\nevent: update\ndata: {tenant}-canary-2\n\n"
            else:
                frame = "event: revoked\ndata: {}\n\n"
            self.wfile.write(frame.encode())
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass


@contextmanager
def fixture(vulnerable=False):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.allowed = {"a", "b"}
    server.vulnerable = vulnerable
    server.release = threading.Event()
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.release.set()
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


@contextmanager
def stream(server, path="a", token="a", cursor=None):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    headers = {"Authorization": "Bearer token-" + token}
    if cursor is not None:
        headers["Last-Event-ID"] = cursor
    try:
        connection.request("GET", "/" + path, headers=headers)
        yield connection.getresponse()
    finally:
        connection.close()


def event(response):
    fields = {}
    while True:
        line = response.readline()
        if not line or line == b"\n":
            return fields
        key, value = line.decode().rstrip("\n").split(":", 1)
        fields[key] = value.strip()


class StreamLab(unittest.TestCase):
    def test_new_events_stop_after_revocation(self):
        with fixture() as server, stream(server) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(event(response)["data"], "a-canary-1")
            server.allowed.remove("a")
            server.release.set()
            result = event(response)
            self.assertEqual(result, {"event": "revoked", "data": "{}"})

    def test_weak_handshake_only_policy_is_detectable(self):
        with fixture(vulnerable=True) as server, stream(server) as response:
            event(response)
            server.allowed.remove("a")
            server.release.set()
            self.assertEqual(event(response)["data"], "a-canary-2")

    def test_foreign_tenant_is_denied(self):
        with fixture() as server, stream(server, path="b", token="a") as response:
            self.assertEqual(response.status, 403)

    def test_foreign_replay_cursor_is_denied(self):
        with fixture() as server, stream(server, cursor="b:1") as response:
            self.assertEqual(response.status, 403)

    def test_reconnect_reauthorizes(self):
        with fixture() as server:
            server.allowed.remove("a")
            with stream(server, cursor="a:1") as response:
                self.assertEqual(response.status, 403)

    def test_owned_resume_and_malformed_cursor(self):
        with fixture() as server:
            with stream(server, cursor="a:1") as response:
                self.assertEqual(event(response)["id"], "a:2")
                server.release.set()
            with stream(server, cursor="a:invalid") as response:
                self.assertEqual(response.status, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
