"""Retire explicitly previewed archived chats after the owned Harness exits.

Only native session directories and selected project-archive rows are eligible.
Workspace paths never become deletion roots. The browser submits identities and
a preview token; no arbitrary filesystem path is accepted from the UI.
"""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from app.cli.files import write_text


def digest(value):
    return hashlib.sha256(value).hexdigest()


def admit(directory, port):
    try:
        return _admit(directory, port)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # An unavailable activity probe must never enter the launcher's shutdown
        # finally block. Reject only this cleanup request and leave work running.
        path = Path(directory) / "cleanup/request.json"
        try:
            request = json.loads(path.read_text())
            job_id = request.get("id", "")
            if not re.fullmatch(r"[a-f0-9]{32}", job_id):
                return False
            write_text(
                path.with_name(job_id + ".json"),
                json.dumps(
                    {
                        "id": job_id,
                        "state": "failed",
                        "bytes_removed": 0,
                        "error": (
                            "Cleanup activity could not be verified. "
                            "Running work and chat files were retained."
                        ),
                    }
                ),
            )
            path.unlink()
        except (OSError, ValueError, TypeError, AttributeError):
            # Malformed/unreadable control data stays available for diagnosis.
            # It cannot turn this refusal into an exception that stops Harness.
            pass
        return False


def _admit(directory, port):
    """Recheck native agents, inboxes and jobs immediately before graceful stop."""

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *_args):
            return None

    directory = Path(directory)
    state = json.loads((directory / "runtime.json").read_text())
    browser = json.loads((directory / "browser.json").read_text())
    pending_path = directory / "cleanup/request.json"
    pending = json.loads(pending_path.read_text())
    job_id = pending.get("id", "")
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ValueError("Invalid cleanup identity")
    receipt_path = pending_path.with_name(job_id + ".json")
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if receipt.get("state") == "running":
            receipt.update(
                state="interrupted",
                error=(
                    "Cleanup was interrupted after it began. Inspect its receipt before retrying. "
                    "No cleanup operations were replayed."
                ),
            )
            write_text(receipt_path, json.dumps(receipt))
        pending_path.unlink()
        return False
    launch = urlsplit(browser["url"])
    if (
        browser["instance"] != state["instance"]
        or launch.scheme != "http"
        or (
            launch.hostname != "127.0.0.1"
            or launch.port != port
            or launch.username
            or launch.password
        )
    ):
        raise ValueError("Cleanup owner is unverified")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        opener.open(browser["url"], timeout=5).close()
        raise ValueError("Normal browser authentication was not available")
    except HTTPError as response:
        if response.code != 303 or response.headers.get("Location") != "/":
            raise ValueError("Normal browser authentication was rejected") from None
        cookie = response.headers.get("Set-Cookie", "").split(";", 1)[0]
        response.close()
    if not cookie:
        raise ValueError("Normal browser authentication was unavailable")
    origin = f"http://127.0.0.1:{port}"
    request = Request(
        origin + "/api/deepbridge-cleanup",
        data=json.dumps({"op": "admission", "id": pending["id"]}).encode(),
        headers={"Origin": origin, "Cookie": cookie, "Content-Type": "application/json"},
    )
    try:
        with opener.open(request, timeout=5) as response:
            if json.loads(response.read(1024)).get("idle") is not True:
                raise ValueError("Native cleanup admission is unverified")
    except HTTPError:
        receipt = {
            "id": pending["id"],
            "state": "failed",
            "bytes_removed": 0,
            "error": (
                "Work became active before cleanup. No chat files were removed. "
                "Preview again after it finishes."
            ),
        }
        if not re.fullmatch(r"[a-f0-9]{32}", pending["id"]):
            raise ValueError("Invalid cleanup identity") from None
        write_text(directory / "cleanup" / (pending["id"] + ".json"), json.dumps(receipt))
        pending_path.unlink()
        return False
    return True


def encode_segment(value):
    raw = value.encode("utf-16-be", errors="surrogatepass")
    return "".join(
        chr(code) if re.fullmatch(r"[A-Za-z0-9._-]", chr(code)) else f"~{code:04X}"
        for code in (int.from_bytes(raw[i : i + 2], "big") for i in range(0, len(raw), 2))
    )


def project_key(value):
    parts = re.split(r"[/\\:]+", value)
    return (
        "--" + ("-".join(encode_segment(part) for part in parts).lstrip("-") or "root")[:251] + "--"
    )


def under(root, path):
    return path != root and root in path.parents


def regular(path, root, protected):
    root = root.resolve(strict=True)
    if not under(root, path.resolve(strict=True)):
        raise ValueError("Cleanup path escaped managed storage")
    for parent in (path, *path.parents):
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError("Linked cleanup storage retained")
    if any(
        (path.resolve() == p or under(p, path.resolve())) and not under(p, root) for p in protected
    ):
        raise ValueError("Protected project path retained")
    info = path.stat()
    if not path.is_file() or info.st_nlink != 1:
        raise ValueError("Non-regular or shared file retained")
    return {"bytes": info.st_size, "sha256": digest(path.read_bytes())}


def archive_state(path, selected):
    if not path.exists():
        return None
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Linked archive retained")
    checksum = hashlib.sha256()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        seen = 0
        for session, seq, _value, sha in db.execute(
            "SELECT session,seq,json,sha256 FROM events ORDER BY session,seq"
        ):
            seen += 1
            if seen > 200000:
                raise ValueError("Archive exceeds bounded cleanup scan")
            if session in selected:
                checksum.update(f"{session}\0{seq}\0{sha}\n".encode())
        for item, revision, value in db.execute("SELECT id,revision,json FROM records ORDER BY id"):
            checksum.update(f"{item}\0{revision}\0{value}\n".encode())
    return checksum.hexdigest()


@contextmanager
def session_lease(path):
    """Honor the native kernel lease; never remove a live owner's lock."""
    if os.name != "posix":
        raise RuntimeError("Native chat retirement runs in its WSL owner")
    import fcntl

    lock = path / "session.lock"
    with lock.open("r+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if os.fstat(handle.fileno()).st_ino != lock.stat().st_ino:
            raise ValueError("Session lock identity changed")
        yield


def execute(
    directory,
    session_root,
    archive_root,
    gateway,
    *,
    lease=session_lease,
    metadata=None,
    request_name="request.json",
):
    """Retire previewed data after the owning native sessions release their leases."""
    directory, session_root, archive_root = map(Path, (directory, session_root, archive_root))
    if request_name != "request.json" and not re.fullmatch(
        r"live-[a-f0-9]{32}\.json", request_name
    ):
        raise ValueError("Invalid native cleanup request name")
    request_path = directory / request_name
    if not request_path.exists():
        return None
    request = json.loads(request_path.read_text(encoding="utf-8"))
    job_id = request.get("id", "")
    if not re.fullmatch(r"[a-f0-9]{32}", job_id):
        raise ValueError("Invalid cleanup request identity")
    receipt_path = directory / (job_id + ".json")
    if receipt_path.exists():
        raise ValueError("Cleanup receipt already exists; request was not replayed")
    result = {
        "id": job_id,
        "state": "failed",
        "bytes_removed": 0,
        "files_removed": 0,
        "project_files_preserved": True,
        "kept_files": [],
        "compaction_pending": False,
        "mode": "delete",
        "reconnect": request_name == "request.json",
    }
    try:
        if request.get("version") != 1 or request.get("mode") != "delete":
            raise ValueError("Unsupported cleanup request")
        if not 0 <= time.time() * 1000 - request["createdAt"] <= 300000:
            raise ValueError("Cleanup request expired")
        headers = request["headers"]
        if not 1 <= len(headers) <= 50 or len({h["id"] for h in headers}) != len(headers):
            raise ValueError("Invalid cleanup selection")
        selected = {h["id"] for h in headers}
        protected = [Path(p).resolve() for p in request["inventory"]["protectedPaths"]]
        protected.extend(Path(h["cwd"]).resolve() for h in headers)
        roots = {session_root / project_key(h["cwd"]) / encode_segment(h["id"]) for h in headers}
        session_root = session_root.resolve(strict=True)
        expected = request["inventory"]["files"]
        by_path = {}
        for item in expected:
            rel = Path(item["path"])
            if rel.is_absolute() or ".." in rel.parts or "\\" in item["path"]:
                raise ValueError("Invalid cleanup file path")
            path = session_root / rel
            if not any(under(root, path) for root in roots) or path in by_path:
                raise ValueError("Cleanup file is outside selected session storage")
            by_path[path] = item
        entries = [p for root in roots for p in root.rglob("*")]
        if any(p.is_symlink() for p in entries) or session_root.is_symlink():
            raise ValueError("Linked session storage retained")
        actual = {p for p in entries if not p.is_dir()}
        if actual != set(by_path):
            raise ValueError("Chat files changed after preview")
        keep = set(request["keep"])
        if not keep <= {v["path"] for v in expected if not v["required"]}:
            raise ValueError("Invalid kept-file selection")
        archives = {}
        for info in request["inventory"]["archives"]:
            if not re.fullmatch(r"[a-f0-9]{64}", info["project"]):
                raise ValueError("Invalid project archive identity")
            if info["project"] not in {digest(h["cwd"].encode()) for h in headers}:
                raise ValueError("Archive is outside selected projects")
            path = archive_root.resolve() / info["project"] / "project.sqlite"
            if archive_state(path, selected) != info["digest"]:
                raise ValueError("Archive changed after preview")
            archives[path] = info
        with ExitStack() as stack:
            for root in sorted(roots):
                if root.is_symlink() or not under(session_root, root.resolve(strict=True)):
                    raise ValueError("Linked or escaped session directory retained")
                stack.enter_context(lease(root))
            for path, info in by_path.items():
                if regular(path, session_root, protected) != {
                    k: info[k] for k in ("bytes", "sha256")
                }:
                    raise ValueError("Chat file changed after preview")
            if metadata is not None:
                metadata("verify")
            # Acquire every archive transaction before retiring any original data.
            writers = []
            for path, info in archives.items():
                if info["digest"] is not None:
                    db = stack.enter_context(closing(sqlite3.connect(path, timeout=2)))
                    stack.enter_context(db)
                    db.execute("BEGIN IMMEDIATE")
                    if archive_state(path, selected) != info["digest"]:
                        raise ValueError("Archive changed during cleanup admission")
                    writers.append((db, path))
            # The gateway validates its original preview and does not replay prompts.
            write_text(receipt_path, json.dumps({**result, "state": "running"}))
            remote = gateway(request["gatewayToken"])
            result["bytes_removed"] += remote["bytes_removed"]
            result["gateway_cleanup"] = remote["state"]
            if metadata is not None:
                metadata("delete")
                result["cache_records_removed"] = len(request["inventory"]["metadata"])
            for db, archive_path in writers:
                db.execute("CREATE TABLE IF NOT EXISTS deleted_sessions(session TEXT PRIMARY KEY)")
                project = archives[archive_path]["project"]
                for sid in {h["id"] for h in headers if digest(h["cwd"].encode()) == project}:
                    db.execute("DELETE FROM events WHERE session=?", (sid,))
                    db.execute("DELETE FROM cursors WHERE session=?", (sid,))
                    db.execute(
                        "DELETE FROM records WHERE id IN (?,?)",
                        ("checkpoint/" + sid, "manifest/" + sid),
                    )
                    db.execute("INSERT OR IGNORE INTO deleted_sessions VALUES(?)", (sid,))
                db.commit()
            kept_root = directory / "kept" / job_id
            for path, info in by_path.items():
                if regular(path, session_root, protected)["sha256"] != info["sha256"]:
                    raise ValueError("File changed during cleanup; remainder retained")
                if info["path"] in keep:
                    destination = kept_root / info["path"]
                    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    if destination.exists() or destination.parent.is_symlink():
                        raise ValueError("Kept-file destination already exists")
                    # Cross-device fallback copies and verifies before unlinking the source.
                    shutil.copyfile(path, destination)
                    destination.chmod(0o600)
                    if digest(destination.read_bytes()) != info["sha256"]:
                        raise ValueError("Kept-file verification failed; original retained")
                    result["kept_files"].append(str(destination))
                else:
                    result["bytes_removed"] += info["bytes"]
                path.unlink()
                result["files_removed"] += 1
            for root in roots:
                for child in sorted(
                    (p for p in root.rglob("*") if p.is_dir()),
                    key=lambda p: len(p.parts),
                    reverse=True,
                ):
                    child.rmdir()
                root.rmdir()
            for db, path in writers:
                old_size = path.stat().st_size
                try:
                    if shutil.disk_usage(path.parent).free < old_size * 2 + 256 * 1024**2:
                        result["compaction_pending"] = True
                        continue
                    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    db.execute("VACUUM")
                    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    result["bytes_removed"] += max(0, old_size - path.stat().st_size)
                except sqlite3.Error:
                    result["compaction_pending"] = True
            result["state"] = "completed"
            result["chats_removed"] = len(headers)
    except Exception as error:
        result["error"] = (
            str(error)[:240]
            if isinstance(error, ValueError)
            else (
                "Cleanup could not finish; inspect this receipt before retrying. "
                "Remaining files retained."
            )
        )
    write_text(receipt_path, json.dumps(result))
    request_path.unlink()
    return result
