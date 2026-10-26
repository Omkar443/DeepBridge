"""Bounded, flow-controlled channels over one WSL interop pipe; no byte replay."""

import os
import queue
import socket
import struct
import sys
import threading
from contextlib import suppress
from dataclasses import dataclass, field
from time import monotonic

HEADER = struct.Struct("!IBI")
OPEN, DATA, EOF, CLOSE, OPEN_WINDOWED, CREDIT = 1, 2, 3, 4, 5, 6
BLOCK, CAPACITY, WINDOW = 32768, 16, 4
STALL_SECONDS = 10


@dataclass(eq=False)
class Channel:
    number: int
    windowed: bool = False
    incoming: queue.Queue = field(default_factory=lambda: queue.Queue(WINDOW))
    outgoing: queue.Queue = field(default_factory=lambda: queue.Queue(WINDOW))
    closed: threading.Event = field(default_factory=threading.Event)
    output_lock: threading.Lock = field(default_factory=threading.Lock)
    conn: object = None
    scheduled: bool = False
    close_pending: bool = False
    owners: int = 1


def pipe_io(stream, writing=False):
    # Raw descriptor I/O avoids buffered-stdio locks if a daemon pipe worker
    # remains blocked in the OS after the other process stops making progress.
    try:
        fd = stream.fileno()
        if os.name == "nt":
            import msvcrt

            msvcrt.setmode(fd, os.O_BINARY)
    except (AttributeError, OSError, ValueError):
        return stream.write if writing else stream.read
    return (lambda data: os.write(fd, data)) if writing else (lambda size: os.read(fd, size))


def multiplex_peer(port: int) -> None:
    channels, threads = {}, set()
    registry_lock = threading.Lock()
    slots = threading.BoundedSemaphore(CAPACITY)
    closing, failed = threading.Event(), threading.Event()
    frames, ready = queue.Queue(CAPACITY * WINDOW), queue.Queue(CAPACITY * WINDOW)
    write_started = [None]
    read = pipe_io(sys.stdin.buffer)
    write = pipe_io(sys.stdout.buffer, writing=True)

    def spawn(operation, *args):
        def run():
            try:
                operation(*args)
            except (OSError, RuntimeError, ValueError):
                failed.set()
            finally:
                with registry_lock:
                    threads.discard(threading.current_thread())

        thread = threading.Thread(target=run, daemon=True)
        with registry_lock:
            threads.add(thread)
        thread.start()

    def schedule(state):
        # Called with state.output_lock. One ready entry per channel.
        if not state.scheduled:
            state.scheduled = True
            try:
                ready.put_nowait(state)
            except queue.Full:
                failed.set()

    def emit(state, kind, payload):
        deadline = monotonic() + STALL_SECONDS
        while not closing.is_set() and not state.closed.is_set():
            try:
                state.outgoing.put((kind, payload), timeout=0.1)
                with state.output_lock:
                    schedule(state)
                return True
            except queue.Full:
                if monotonic() >= deadline:
                    return False
        return False

    def remove(state, notify=True):
        with registry_lock:
            if channels.get(state.number) is state:
                channels.pop(state.number)
            state.closed.set()
            conn, state.conn = state.conn, None
        if conn is not None:
            with suppress(OSError):
                conn.shutdown(socket.SHUT_RDWR)
            conn.close()
        with state.output_lock:
            if notify and not closing.is_set():
                # CLOSE needs no queue space and never blocks the dispatcher.
                state.close_pending = True
                schedule(state)

    def owner_finished(state):
        with registry_lock:
            state.owners -= 1
            if not state.owners:
                slots.release()

    def download(state, conn):
        try:
            while not closing.is_set() and not state.closed.is_set():
                try:
                    payload = conn.recv(BLOCK)
                except TimeoutError:
                    continue  # Quiet generation is not a blocked write.
                if not payload or not emit(state, DATA, payload):
                    break
        except OSError:
            pass
        finally:
            remove(state)
            owner_finished(state)

    def upload(state):
        try:
            conn = socket.create_connection(("127.0.0.1", port), timeout=5)
            conn.settimeout(STALL_SECONDS)
            with registry_lock:
                rejected = closing.is_set() or state.closed.is_set()
                if not rejected:
                    state.conn = conn
                    state.owners += 1
            if rejected:
                conn.close()
                return
            spawn(download, state, conn)
            if state.windowed and not emit(state, CREDIT, bytes([WINDOW])):
                remove(state)
                return
            while not closing.is_set() and not state.closed.is_set():
                try:
                    payload = state.incoming.get(timeout=0.1)
                except queue.Empty:
                    continue
                if payload is None:
                    conn.shutdown(socket.SHUT_WR)
                    return  # Download owner retains the half-open socket.
                conn.sendall(payload)
                if state.windowed and not emit(state, CREDIT, b"\x01"):
                    break
            remove(state)
        except OSError:
            remove(state)
        finally:
            owner_finished(state)

    def read_exact(size):
        value = bytearray()
        while len(value) < size:
            chunk = read(size - len(value))
            if not chunk:
                if value:
                    raise RuntimeError("Truncated bridge frame")
                return None
            value.extend(chunk)
        return bytes(value)

    def input_frames():
        while not closing.is_set():
            header = read_exact(HEADER.size)
            item = None
            if header is not None:
                channel, kind, size = HEADER.unpack(header)
                if (
                    not channel
                    or size > BLOCK
                    or kind not in {OPEN, OPEN_WINDOWED, DATA, EOF, CLOSE}
                    or (kind != DATA and size)
                ):
                    raise RuntimeError("Invalid bridge frame")
                payload = read_exact(size) if size else b""
                if payload is None:
                    raise RuntimeError("Truncated bridge payload")
                item = channel, kind, payload
            while not closing.is_set():
                try:
                    frames.put(item, timeout=0.1)
                    break
                except queue.Full:
                    continue
            if item is None:
                return

    def output_frames():
        while not closing.is_set():
            try:
                state = ready.get(timeout=0.1)
            except queue.Empty:
                continue
            with state.output_lock:
                try:
                    kind, payload = state.outgoing.get_nowait()
                except queue.Empty:
                    if not state.close_pending:
                        state.scheduled = False
                        continue
                    kind, payload = CLOSE, b""
                    state.close_pending = False
            data = HEADER.pack(state.number, kind, len(payload)) + payload
            write_started[0] = monotonic()
            while data:
                count = write(data)
                if not count:
                    raise RuntimeError("Bridge pipe write failed")
                data = data[count:]
            write_started[0] = None
            with state.output_lock:
                if not state.outgoing.empty() or state.close_pending:
                    state.scheduled = False
                    schedule(state)
                else:
                    state.scheduled = False

    spawn(input_frames)
    spawn(output_frames)
    try:
        while True:
            if failed.is_set() or (
                write_started[0] is not None and monotonic() - write_started[0] > STALL_SECONDS
            ):
                raise RuntimeError("Bridge pipe stalled or failed")
            try:
                item = frames.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                break
            channel, kind, payload = item
            if kind in {OPEN, OPEN_WINDOWED}:
                with registry_lock:
                    existing = channels.get(channel)
                if existing is not None:
                    remove(existing)
                    continue
                state = Channel(channel, windowed=kind == OPEN_WINDOWED)
                if not slots.acquire(blocking=False):
                    remove(state)
                    continue
                with registry_lock:
                    channels[channel] = state
                spawn(upload, state)
            else:
                with registry_lock:
                    state = channels.get(channel)
                if state is None:
                    continue
                if kind == CLOSE:
                    remove(state, notify=False)
                else:
                    try:
                        state.incoming.put_nowait(None if kind == EOF else payload)
                    except queue.Full:
                        remove(state)
    finally:
        closing.set()
        for state in list(channels.values()):
            remove(state, notify=False)
        deadline = monotonic() + 2
        with registry_lock:
            active = list(threads)
        for thread in active:
            thread.join(max(0, deadline - monotonic()))
