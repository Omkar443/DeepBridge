"""Bounded binary multiplexing over one persistent WSL interop process."""

import socket
import struct
import sys
import threading
from contextlib import suppress
from time import monotonic

HEADER = struct.Struct("!IBI")
OPEN, DATA, EOF, CLOSE = 1, 2, 3, 4
BLOCK = 32768
CAPACITY = 16


def multiplex_peer(port: int) -> None:
    connections = {}
    output_lock = threading.Lock()
    registry_lock = threading.Lock()
    threads = set()
    closing = threading.Event()

    def emit(channel, kind, payload=b""):
        if closing.is_set():
            return
        with output_lock:
            sys.stdout.buffer.write(HEADER.pack(channel, kind, len(payload)) + payload)
            sys.stdout.buffer.flush()

    def remove(channel):
        with registry_lock:
            conn = connections.pop(channel, None)
        if conn:
            with suppress(OSError):
                conn.shutdown(socket.SHUT_RDWR)
            conn.close()

    def download(channel, conn):
        try:
            while payload := conn.recv(BLOCK):
                emit(channel, DATA, payload)
        except OSError:
            pass
        finally:
            remove(channel)
            with suppress(OSError):
                emit(channel, CLOSE)
            with registry_lock:
                threads.discard(threading.current_thread())

    try:
        while header := sys.stdin.buffer.read(HEADER.size):
            if len(header) != HEADER.size:
                raise RuntimeError("Truncated frame")
            channel, kind, size = HEADER.unpack(header)
            if not channel or size > BLOCK or kind not in {OPEN, DATA, EOF, CLOSE}:
                raise RuntimeError("Invalid frame")
            payload = sys.stdin.buffer.read(size)
            if len(payload) != size or (kind != DATA and size):
                raise RuntimeError("Invalid frame payload")
            if kind == OPEN:
                with registry_lock:
                    full = channel in connections or len(connections) >= CAPACITY
                if full:
                    emit(channel, CLOSE)
                    continue
                try:
                    conn = socket.create_connection(("127.0.0.1", port), timeout=5)
                    conn.settimeout(None)
                except OSError:
                    emit(channel, CLOSE)
                    continue
                with registry_lock:
                    connections[channel] = conn
                thread = threading.Thread(target=download, args=(channel, conn), daemon=True)
                with registry_lock:
                    threads.add(thread)
                thread.start()
            else:
                with registry_lock:
                    conn = connections.get(channel)
                if not conn:
                    continue
                try:
                    if kind == DATA:
                        conn.sendall(payload)
                    elif kind == EOF:
                        conn.shutdown(socket.SHUT_WR)
                    else:
                        remove(channel)
                except OSError:
                    remove(channel)
                    emit(channel, CLOSE)
    finally:
        closing.set()
        for channel in list(connections):
            remove(channel)
        deadline = monotonic() + 2
        with registry_lock:
            active = list(threads)
        for thread in active:
            thread.join(max(0, deadline - monotonic()))
