"""Actual cross-origin image-event lab. Requires existing Playwright/Chromium."""

import argparse
import base64
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aY1cAAAAASUVORK5CYII="
)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        image = path in {"/vulnerable", "/protected"}
        status = 200 if not image or self.server.secret_state else 404
        self.server.last_observation = (path, self.server.secret_state, status)
        body = PNG if image and status == 200 else b"<html>attacker fixture</html>"
        self.send_response(status)
        self.send_header("Content-Type", "image/png" if image else "text/html")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if path == "/protected":
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(body)


@contextmanager
def server():
    instance = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    instance.secret_state = False
    worker = threading.Thread(target=instance.serve_forever, daemon=True)
    worker.start()
    try:
        yield instance
    finally:
        instance.shutdown()
        instance.server_close()
        worker.join(timeout=3)


PROBE = """url => new Promise(resolve => {
  const image = new Image();
  const timer = setTimeout(() => { image.src = ''; resolve('timeout'); }, 4000);
  const finish = value => { clearTimeout(timer); image.remove(); resolve(value); };
  image.onload = () => finish('load');
  image.onerror = () => finish('error');
  image.src = url;
  document.body.appendChild(image);
})"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--channel",
        choices=("chromium", "chrome", "msedge"),
        default="chromium",
        help="Use the managed Chromium or an already installed browser",
    )
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit(
            "BLOCKED: use a Python runtime with existing Playwright and Chromium"
        ) from None
    with server() as attacker, server() as target, sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True, channel=args.channel, timeout=10000)
        except Exception as exc:
            raise SystemExit(
                "BLOCKED: no usable local browser; choose an installed --channel or runtime"
            ) from exc
        try:
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{attacker.server_port}/", timeout=5000)
            results = []
            for endpoint in ("vulnerable", "protected"):
                for state in (False, True, True, False):
                    target.secret_state = state
                    # A unique URL avoids reuse of a decoded image in the same document.
                    url = f"http://127.0.0.1:{target.server_port}/{endpoint}?trial={len(results)}"
                    observation = page.evaluate(PROBE, url)
                    expected = "load" if endpoint == "vulnerable" and state else "error"
                    if observation != expected:
                        raise AssertionError(
                            (
                                endpoint,
                                state,
                                expected,
                                observation,
                                getattr(target, "last_observation", None),
                            )
                        )
                    results.append((endpoint, state, observation))
            print(
                f"PASS: 8 browser observations; Chromium {browser.version}; "
                "cross-origin, same-site fixture"
            )
            for result in results:
                print(result)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
