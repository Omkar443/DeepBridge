import os
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


def test_native_harness_checker_handles_spaces_unicode_and_isolated_home(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is needed for the native Harness checker fixture")
    root = tmp_path / "portable λ with spaces"
    (root / "scripts").mkdir(parents=True)
    script = root / "scripts/check_harness.mjs"
    shutil.copyfile(Path(__file__).resolve().parents[2] / "scripts/check_harness.mjs", script)
    entry = root / "harness runtime.mjs"
    entry.write_text(
        """import {readFileSync} from 'node:fs';
if (!process.env.DSH_HOME.endsWith('isolated home')) process.exit(8);
process.stdout.write(['.tmp/seekbridge-check.txt', '.tmp/seekbridge-check-second.txt']
  .map(p=>readFileSync(p,'utf8').trim()).join('/'));
""",
        encoding="utf-8",
    )
    authenticated = threading.Event()

    class Ready(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/ready" and self.headers.get("Authorization") == "Bearer PRIVATE_KEY":
                authenticated.set()
                self.send_response(200)
            else:
                self.send_response(401)
            self.end_headers()

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Ready)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        (root / "seekbridge.dsh.yml").write_text(
            '[{"config":{"providers":{"seekbridge":{"baseURL":"http://127.0.0.1:'
            + str(port)
            + '/v1"}}}}]',
            encoding="utf-8",
        )
        env = {
            **os.environ,
            "SEEKBRIDGE_API_KEY": "PRIVATE_KEY",
            "SEEKBRIDGE_DSH_ENTRY": str(entry),
            "SEEKBRIDGE_CHECK_HOME": str(root / "isolated home"),
        }
        result = subprocess.run(
            [node, str(script)], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=20
        )
        assert result.returncode == 0, result.stderr
        assert authenticated.is_set()
        assert "PASS:" in result.stdout and "PRIVATE_KEY" not in result.stdout + result.stderr
        assert not (root / ".data/dsh-validation").exists()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
