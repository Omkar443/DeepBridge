"""Metadata-only ownership/resource gates for the isolated Windows soak."""

import ctypes
import time


def process_table():
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("usage", wintypes.DWORD),
            ("pid", wintypes.DWORD),
            ("heap", ctypes.c_size_t),
            ("module", wintypes.DWORD),
            ("threads", wintypes.DWORD),
            ("parent", wintypes.DWORD),
            ("priority", wintypes.LONG),
            ("flags", wintypes.DWORD),
            ("name", wintypes.WCHAR * 260),
        ]

    kernel = ctypes.windll.kernel32
    kernel.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise OSError("Process metadata snapshot unavailable")
    result = {}
    try:
        entry = Entry()
        entry.size = ctypes.sizeof(entry)
        more = kernel.Process32FirstW(ctypes.c_void_p(snapshot), ctypes.byref(entry))
        while more:
            result[entry.pid] = {"parent": entry.parent, "name": entry.name.lower()}
            more = kernel.Process32NextW(ctypes.c_void_p(snapshot), ctypes.byref(entry))
    finally:
        kernel.CloseHandle(ctypes.c_void_p(snapshot))
    return result


def metadata(pid):
    class Memory(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
            (name, ctypes.c_size_t)
            for name in (
                "peak_rss",
                "rss",
                "peak_pool",
                "pool",
                "peak_nonpaged",
                "nonpaged",
                "pagefile",
                "peak_pagefile",
            )
        ]

    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x410, False, pid)
    if not handle:
        return None
    try:
        memory, handles = Memory(), ctypes.c_ulong()
        created, ended, system, user = (ctypes.c_ulonglong() for _ in range(4))
        memory.cb = ctypes.sizeof(memory)
        if not kernel.GetProcessTimes(
            ctypes.c_void_p(handle),
            ctypes.byref(created),
            ctypes.byref(ended),
            ctypes.byref(system),
            ctypes.byref(user),
        ):
            return None
        if ended.value:
            return None
        ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(handle), ctypes.byref(memory), memory.cb
        )
        kernel.GetProcessHandleCount(ctypes.c_void_p(handle), ctypes.byref(handles))
        return {"created": created.value, "rss": memory.rss, "handles": handles.value}
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


class Resources:
    def __init__(self):
        self.owned = {}
        self.baseline = None

    def sample(self, gateway):
        table = process_table()
        root = metadata(gateway.pid)
        if root is None:
            raise RuntimeError("Owned gateway exited before its resource sample")
        metrics = {gateway.pid: root}
        while True:
            added = {}
            for pid, entry in table.items():
                parent = metrics.get(entry["parent"])
                if pid in metrics or parent is None:
                    continue
                item = metadata(pid)
                # A Windows creator PID is not a durable parent identity: it
                # can have been reused while the older child remains alive.
                if item is not None and item["created"] >= parent["created"]:
                    added[pid] = item
            if not added:
                break
            metrics.update(added)
        now = time.monotonic()
        for pid, item in metrics.items():
            self.owned[(pid, item["created"])] = {
                "last_seen": now,
                "name": table.get(pid, {}).get("name", "unknown"),
                "parent": table.get(pid, {}).get("parent"),
            }
        orphans = 0
        orphaned_processes = []
        for (pid, created), previous in list(self.owned.items()):
            if pid in metrics and metrics[pid]["created"] == created:
                continue
            item = metadata(pid)
            if item is None or item["created"] != created:
                del self.owned[(pid, created)]
            elif now - previous["last_seen"] > 30:
                orphans += 1
                if len(orphaned_processes) < 64:
                    orphaned_processes.append(
                        {
                            "pid": pid,
                            "created": created,
                            "name": previous["name"],
                            "parent": previous["parent"],
                            "seconds_since_owned": round(now - previous["last_seen"], 3),
                        }
                    )
        browsers = [
            item
            for pid, item in metrics.items()
            if table.get(pid, {}).get("name") in {"chrome.exe", "chromium.exe"}
        ]
        hosts = [
            item
            for pid, item in metrics.items()
            if table.get(pid, {}).get("name", "").startswith("python")
        ]
        return {
            "gateway_rss": sum(item["rss"] for item in hosts),
            "gateway_handles": sum(item["handles"] for item in hosts),
            "browser_rss": sum(item["rss"] for item in browsers),
            "browser_processes": len(browsers),
            "owned_descendants": len(metrics) - 1,
            "orphaned_owned_processes": orphans,
            "orphaned_processes": orphaned_processes,
        }

    def check(self, sample):
        if sample.get("provider_mounted_rows", 0) > 160:
            raise RuntimeError("Synthetic provider exceeded its native mounted-row window")
        if sample["orphaned_owned_processes"]:
            raise RuntimeError("Owned browser/driver descendants outlived restart cleanup")
        if sample["elapsed_seconds"] < 180 or not sample.get("harness"):
            return
        if self.baseline is None:
            self.baseline = sample
        base, node = self.baseline, sample["harness"]
        limits = {
            "request_owners": 0,
            "service_owners": 0,
            "pending": 0,
            "retiring_targets": 0,
            "tasks": base["tasks"] + 20,
            "gateway_handles": base["gateway_handles"] + 100,
            "gateway_rss": base["gateway_rss"] + 128 * 1024**2,
            "browser_processes": base["browser_processes"] + 8,
            "browser_rss": base["browser_rss"] + 768 * 1024**2,
        }
        for key, maximum in limits.items():
            if sample[key] > maximum:
                raise RuntimeError(f"Soak resource gate exceeded: {key}")
        for key, maximum in {
            "handles": base["harness"]["handles"] + 12,
            "heapUsed": base["harness"]["heapUsed"] + 128 * 1024**2,
            "rss": base["harness"]["rss"] + 256 * 1024**2,
            "activeAgents": 1,
        }.items():
            if node[key] > maximum:
                raise RuntimeError(f"Soak Harness resource gate exceeded: {key}")
