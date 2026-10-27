"""Own a disposable installed-SDK host; retain failed fixtures for diagnosis."""

import json
import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def branding_fixture():
    work = ROOT / ".tmp" / ("branding-ui-" + str(time.time_ns()))
    work.mkdir(parents=True)
    wsl = ["wsl.exe", "-d", os.environ.get("SEEKBRIDGE_WSL_DISTRO", "kali-linux")]
    if user := os.environ.get("SEEKBRIDGE_WSL_USER"):
        wsl += ["-u", user]

    def linux(path):
        return subprocess.check_output(
            [*wsl, "--exec", "/usr/bin/wslpath", "-u", str(path)], text=True
        ).strip()

    linux_root, linux_work = linux(ROOT), linux(work)
    discover = """import json,sys,shutil
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from app.cli.deepbridge import node_runtime
node=node_runtime()
paths=[shutil.which('dsh'),Path.home()/'.npm-global/bin/dsh',node.parent/'dsh',
       Path.home()/'.local/share/deepbridge/harness/node_modules/.bin/dsh']
entry=next((Path(p).resolve() for p in paths if p and Path(p).is_file()),None)
if entry is None: raise RuntimeError('Install the pinned Harness SDK before this check')
print(json.dumps({'node':str(node),'entry':str(entry)}))
"""
    runtime = json.loads(
        subprocess.check_output(
            [*wsl, "--exec", "/usr/bin/python3", "-c", discover, linux_root], text=True
        )
    )
    process, success = None, False
    try:
        with (work / "native.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [
                    *wsl,
                    "--exec",
                    "env",
                    "DEEPBRIDGE_BRANDING_FIXTURE=1",
                    "/usr/bin/python3",
                    linux_root + "/scripts/cleanup_ui_host.py",
                    linux_work,
                    runtime["entry"],
                    runtime["node"],
                ],
                stdout=log,
                stderr=log,
            )
            deadline = time.monotonic() + 180
            while not (work / "metadata.json").exists():
                if process.poll() is not None or (work / "failure.json").exists():
                    raise RuntimeError("Disposable branding fixture did not initialize")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Disposable branding fixture startup timed out")
                time.sleep(0.2)
            yield work, json.loads((work / "metadata.json").read_text())["url"]
            success = True
    finally:
        (work / "stop.json").write_text("{}")
        if process is not None:
            process.wait(timeout=45)
        if success:
            calls = json.loads((work / "calls.json").read_text())
            assert calls["model_requests"] == 0
            assert work.resolve().parent == (ROOT / ".tmp").resolve()
            shutil.rmtree(work)
