"""Explicit, local DeepSeek authentication migration from a chosen Firefox profile.

The source is read-only; only DeepSeek cookies and its userToken storage entry
are read. Material lives in memory until the destination browser saves its own
profile. No cookie/token export file, model-facing API, or credential logging.
"""

import asyncio
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from playwright.async_api import async_playwright

from app.browser.launch import launch_options

ORIGIN = "https://chat.deepseek.com"
COOKIE_HOSTS = ("deepseek.com", ".deepseek.com", "chat.deepseek.com", ".chat.deepseek.com")
IMPORT_URL = ORIGIN + "/__seekbridge_local_session_import"
MAX_VALUE = 65536


class SessionImportError(RuntimeError):
    """Messages contain only fixed diagnostic text, never source data."""


@dataclass(repr=False)
class SessionMaterial:
    cookies: list[dict] = field(repr=False)
    local_storage: list[dict] = field(repr=False)

    def summary(self):
        return {
            "origin": ORIGIN,
            "cookies": len(self.cookies),
            "authentication_storage_keys": len(self.local_storage),
            "source_read_only": True,
        }


def snappy_value(data: bytes) -> bytes:
    """Decode a bounded raw Snappy block, including overlapping copies."""
    pos, expected = 0, 0
    for shift in range(0, 35, 7):
        if pos >= len(data):
            raise SessionImportError("Firefox compressed authentication data is truncated.")
        value = data[pos]
        pos += 1
        expected |= (value & 127) << shift
        if value < 128:
            break
    else:
        raise SessionImportError("Firefox compressed authentication length is invalid.")
    if expected > MAX_VALUE:
        raise SessionImportError("Firefox authentication storage exceeds the import limit.")
    output = bytearray()
    while pos < len(data):
        tag = data[pos]
        pos += 1
        kind, size = tag & 3, tag >> 2
        if kind == 0:
            if size >= 60:
                width = size - 59
                if pos + width > len(data):
                    raise SessionImportError("Firefox compressed authentication data is truncated.")
                size = int.from_bytes(data[pos : pos + width], "little")
                pos += width
            size += 1
            if size > expected - len(output) or pos + size > len(data):
                raise SessionImportError("Firefox compressed authentication literal is invalid.")
            output.extend(data[pos : pos + size])
            pos += size
        else:
            width = {1: 1, 2: 2, 3: 4}[kind]
            if pos + width > len(data):
                raise SessionImportError("Firefox compressed authentication data is truncated.")
            offset = int.from_bytes(data[pos : pos + width], "little")
            pos += width
            if kind == 1:
                offset |= (tag & 224) << 3
                size = 4 + ((tag >> 2) & 7)
            else:
                size += 1
            if not 0 < offset <= len(output) or size > expected - len(output):
                raise SessionImportError("Firefox compressed authentication reference is invalid.")
            for _ in range(size):
                output.append(output[-offset])
    if len(output) != expected:
        raise SessionImportError("Firefox compressed authentication length does not match.")
    return bytes(output)


def storage_value(row) -> str:
    raw, conversion, compression, length = row
    if not isinstance(raw, bytes) or len(raw) > MAX_VALUE or not 0 <= length <= MAX_VALUE:
        raise SessionImportError("Firefox authentication storage exceeds the import limit.")
    if compression == 1:
        raw = snappy_value(raw)
    elif compression != 0:
        raise SessionImportError("Firefox authentication compression is unsupported.")
    if conversion not in (0, 1):
        raise SessionImportError("Firefox authentication encoding is unsupported.")
    try:
        text = raw.decode("utf-8" if conversion else "utf-16-le", errors="surrogatepass")
        if len(text.encode("utf-16-le", errors="surrogatepass")) // 2 != length:
            raise SessionImportError("Firefox authentication storage length does not match.")
    except UnicodeError:
        raise SessionImportError("Firefox authentication storage could not be decoded.") from None
    if not text or text in ("null", "undefined"):
        raise SessionImportError("The selected Firefox profile has no saved DeepSeek login token.")
    return text


def read_database(path: Path):
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)
    connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE * 2)
    connection.execute("PRAGMA query_only=ON")
    return connection


def read_firefox_session(profile: Path) -> SessionMaterial:
    profile = profile.expanduser().resolve(strict=True)
    if not profile.is_dir():
        raise SessionImportError("Choose an existing Firefox profile directory.")
    local = profile / "storage/default/https+++chat.deepseek.com/ls/data.sqlite"
    cookies_path = profile / "cookies.sqlite"
    for path in (local, cookies_path):
        if not path.is_file() or not path.resolve().is_relative_to(profile):
            raise SessionImportError(
                "The selected Firefox profile has no supported DeepSeek session."
            )
    try:
        with closing(read_database(local)) as connection:
            row = connection.execute(
                "SELECT value,conversion_type,compression_type,utf16_length "
                "FROM data WHERE key = ?",
                ("userToken",),
            ).fetchone()
            if row is None:
                raise SessionImportError(
                    "The selected Firefox profile has no saved DeepSeek login token."
                )
            token = storage_value(row)
        with closing(read_database(cookies_path)) as connection:
            # Firefox 142/schema 16 migrated expiry from Unix seconds to
            # milliseconds. Playwright always requires seconds.
            cookie_schema = connection.execute("PRAGMA user_version").fetchone()[0]
            rows = connection.execute(
                "SELECT name,value,host,path,expiry,isSecure,isHttpOnly,sameSite "
                "FROM moz_cookies WHERE host IN (?,?,?,?) AND originAttributes = '' LIMIT 257",
                COOKIE_HOSTS,
            ).fetchall()
        if len(rows) > 256:
            raise SessionImportError("DeepSeek cookie count exceeds the import limit.")
        cookies = []
        for name, value, host, path, expiry, secure, http_only, same_site in rows:
            if cookie_schema >= 16:
                expiry /= 1000
            if expiry > 0 and expiry <= time.time():
                continue
            if (
                not isinstance(name, str)
                or not isinstance(value, str)
                or len(name) > 1024
                or len(value.encode()) > MAX_VALUE
                or not path.startswith("/")
            ):
                raise SessionImportError("The selected Firefox session contains an invalid cookie.")
            cookie = {
                "name": name,
                "value": value,
                "domain": host,
                "path": path,
                "secure": bool(secure),
                "httpOnly": bool(http_only),
            }
            if expiry > 0:
                cookie["expires"] = expiry
            if same_site in (1, 2):
                cookie["sameSite"] = {1: "Lax", 2: "Strict"}[same_site]
            elif same_site == 0 and secure:
                cookie["sameSite"] = "None"
            cookies.append(cookie)
        return SessionMaterial(cookies, [{"name": "userToken", "value": token}])
    except (sqlite3.Error, OSError, TypeError, ValueError):
        raise SessionImportError(
            "Firefox session could not be read safely; the source is unchanged."
        ) from None


async def apply_session(context, material: SessionMaterial):
    async def bootstrap(route):
        await route.fulfill(
            status=200, content_type="text/html", body="<title>Local session import</title>"
        )

    # Local fulfillment establishes the exact origin with zero website requests.
    # Nothing runs on the source Firefox profile or an external login endpoint.
    await context.route(IMPORT_URL, bootstrap)
    page = await context.new_page()
    try:
        await page.goto(IMPORT_URL, wait_until="domcontentloaded")
        previous_cookies = [c for c in await context.cookies(ORIGIN) if c["domain"] in COOKIE_HOSTS]
        previous_values = await page.evaluate(
            """items => items.map(item => ({
            name: item.name, value: localStorage.getItem(item.name)
        }))""",
            material.local_storage,
        )

        async def clear_selected_cookies():
            for cookie in await context.cookies(ORIGIN):
                if cookie["domain"] not in COOKIE_HOSTS:
                    continue
                await context.clear_cookies(
                    name=cookie["name"], domain=cookie["domain"], path=cookie["path"]
                )

        try:
            await clear_selected_cookies()
            if material.cookies:
                await context.add_cookies(material.cookies)
            await page.evaluate(
                """items => {
                for (const item of items) localStorage.setItem(item.name, item.value);
            }""",
                material.local_storage,
            )
        except Exception:
            # Roll back only the selected destination authentication state.
            # Source Firefox and unrelated origins are never modified.
            await clear_selected_cookies()
            if previous_cookies:
                await context.add_cookies(previous_cookies)
            await page.evaluate(
                """items => {
                for (const item of items) {
                    if (item.value === null) localStorage.removeItem(item.name);
                    else localStorage.setItem(item.name, item.value);
                }
            }""",
                previous_values,
            )
            raise
    finally:
        await context.unroute(IMPORT_URL, bootstrap)
        await page.close()


async def import_firefox_session(profile: Path, settings) -> dict:
    source = await asyncio.to_thread(lambda: profile.expanduser().resolve(strict=True))
    material = await asyncio.to_thread(read_firefox_session, source)
    destination = await asyncio.to_thread(settings.browser_profile_path.resolve)
    if destination == source or destination.is_relative_to(source):
        raise SessionImportError("Firefox and destination browser profiles must remain separate.")
    await asyncio.to_thread(destination.mkdir, mode=0o700, parents=True, exist_ok=True)
    try:
        async with async_playwright() as pw:
            context = await pw.chromium.launch_persistent_context(
                str(destination),
                headless=False,
                chromium_sandbox=True,
                timeout=settings.page_ready_timeout_seconds * 1000,
                **launch_options(pw, settings.browser_channel),
            )
            try:
                await apply_session(context, material)
            finally:
                await context.close()
    except Exception:
        raise SessionImportError(
            "Destination import did not complete. Close its managed browser and retry; "
            "Firefox remains unchanged. No login request was sent."
        ) from None
    return {
        "imported": True,
        "browser_channel": settings.browser_channel,
        **material.summary(),
        "login_verified": False,
    }
