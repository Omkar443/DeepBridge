import hashlib
import sqlite3
import time

import pytest
from playwright.async_api import Error, async_playwright

from app.browser.launch import launch_options
from app.cli.firefox_session import (
    IMPORT_URL,
    ORIGIN,
    SessionImportError,
    SessionMaterial,
    apply_session,
    read_firefox_session,
    snappy_value,
    storage_value,
)


def literal(data):
    value, header = len(data), bytearray()
    while value >= 128:
        header.append((value & 127) | 128)
        value >>= 7
    header.append(value)
    if len(data) <= 60:
        header.append((len(data) - 1) << 2)
    else:
        width = max(1, ((len(data) - 1).bit_length() + 7) // 8)
        header.append((59 + width) << 2)
        header.extend((len(data) - 1).to_bytes(width, "little"))
    return bytes(header) + data


@pytest.fixture
def source_profile(tmp_path):
    profile = tmp_path / "firefox"
    local = profile / "storage/default/https+++chat.deepseek.com/ls/data.sqlite"
    local.parent.mkdir(parents=True)
    with sqlite3.connect(local) as db:
        db.execute(
            "CREATE TABLE data(key TEXT,value BLOB,conversion_type,compression_type,utf16_length)"
        )
        db.executemany(
            "INSERT INTO data VALUES(?,?,?,?,?)",
            [
                ("userToken", b"SYNTHETIC_AUTH", 1, 0, 14),
                ("unrelatedCache", b"PRIVATE_CACHE_NOT_TO_IMPORT", 1, 0, 27),
            ],
        )
    with sqlite3.connect(profile / "cookies.sqlite") as db:
        db.execute(
            "CREATE TABLE moz_cookies(name,value,host,path,expiry,isSecure,"
            "isHttpOnly,sameSite,originAttributes)"
        )
        future = int(time.time()) + 3600
        db.executemany(
            "INSERT INTO moz_cookies VALUES(?,?,?,?,?,?,?,?,?)",
            [
                ("current", "SYNTHETIC_COOKIE", ".deepseek.com", "/", future, 1, 1, 1, ""),
                ("old", "EXPIRED", ".deepseek.com", "/", 1, 1, 1, 1, ""),
                ("other", "PRIVATE_OTHER_SITE", ".example.test", "/", future, 1, 1, 1, ""),
                (
                    "container",
                    "PRIVATE_CONTAINER",
                    ".deepseek.com",
                    "/",
                    future,
                    1,
                    1,
                    1,
                    "^userContextId=1",
                ),
                (
                    "parent_collision",
                    "PRIVATE_COLLISION",
                    ".deepseek.com.evil.test",
                    "/",
                    future,
                    1,
                    1,
                    1,
                    "",
                ),
            ],
        )
    return profile


def test_source_is_read_only_and_scoped_to_authentication(source_profile):
    files = list(source_profile.rglob("*.sqlite"))
    hashes = {str(p): hashlib.sha256(p.read_bytes()).digest() for p in files}
    material = read_firefox_session(source_profile)
    assert material.local_storage == [{"name": "userToken", "value": "SYNTHETIC_AUTH"}]
    assert [c["name"] for c in material.cookies] == ["current"]
    assert material.cookies[0]["httpOnly"] is True
    assert material.cookies[0]["sameSite"] == "Lax"
    assert "SYNTHETIC" not in repr(material)
    assert "PRIVATE" not in repr(material.summary())
    assert hashes == {str(p): hashlib.sha256(p.read_bytes()).digest() for p in files}
    assert len(list(source_profile.rglob("*.sqlite"))) == 2


@pytest.mark.parametrize("schema", [15, 16, 17])
def test_cookie_expiry_uses_database_schema_units(source_profile, schema):
    expiry = int(time.time()) + 3600
    with sqlite3.connect(source_profile / "cookies.sqlite") as db:
        db.execute(f"PRAGMA user_version={schema}")
        db.execute("UPDATE moz_cookies SET expiry=? WHERE name='current'", (expiry,))
        if schema >= 16:
            db.execute("UPDATE moz_cookies SET expiry=expiry * 1000")
    material = read_firefox_session(source_profile)
    assert [cookie["name"] for cookie in material.cookies] == ["current"]
    assert material.cookies[0]["expires"] == expiry


@pytest.mark.parametrize("compression", [0, 1])
@pytest.mark.parametrize("conversion", [0, 1])
def test_storage_encodings_and_compression_preserve_unicode(compression, conversion):
    text = "Example α🙂" * 8
    raw = text.encode("utf-8" if conversion else "utf-16-le")
    data = literal(raw) if compression else raw
    assert (
        storage_value((data, conversion, compression, len(text.encode("utf-16-le")) // 2)) == text
    )


@pytest.mark.parametrize(
    "block,expected",
    [
        (b"\x06\x04ab\x01\x02", b"ababab"),
        (b"\x08\x04ab\x16\x02\x00", b"abababab"),
        (b"\x08\x04ab\x17\x02\x00\x00\x00", b"abababab"),
    ],
)
def test_snappy_overlapping_copy_formats(block, expected):
    assert snappy_value(block) == expected


@pytest.mark.parametrize(
    "block",
    [
        b"",
        b"\x80",
        b"\xff\xff\xff\xff\xff",
        b"\x01\x00",
        b"\x04\x01\x00",
        b"\x04\x01\x01",
        b"\x01\x08abc",
        b"\x80\x80\x40",
    ],
)
def test_snappy_corruption_and_decompression_limits_fail_closed(block):
    with pytest.raises(SessionImportError):
        snappy_value(block)


def test_absent_authentication_fails_before_any_destination_change(source_profile):
    local = source_profile / "storage/default/https+++chat.deepseek.com/ls/data.sqlite"
    with sqlite3.connect(local) as db:
        db.execute("DELETE FROM data WHERE key='userToken'")
    with pytest.raises(SessionImportError, match="no saved DeepSeek login token"):
        read_firefox_session(source_profile)


@pytest.mark.browser
@pytest.mark.parametrize("fail_import", [False, True])
async def test_local_import_preserves_unrelated_state_and_rolls_back_failure(tmp_path, fail_import):
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, channel="chromium", **launch_options(pw))
        try:
            context = await browser.new_context()
            unexpected = []

            async def block_other_requests(route):
                unexpected.append(route.request.url)
                await route.abort()

            await context.route("**/*", block_other_requests)
            await context.add_cookies(
                [
                    {"name": "old", "value": "OLD", "domain": ".deepseek.com", "path": "/"},
                    {"name": "other", "value": "KEEP", "domain": "example.test", "path": "/"},
                ]
            )
            await context.route(
                IMPORT_URL, lambda route: route.fulfill(body="<title>Fixture</title>")
            )
            page = await context.new_page()
            await page.goto(IMPORT_URL)
            await page.evaluate("localStorage.setItem('userToken','OLD_TOKEN')")
            await page.evaluate("localStorage.setItem('preference','KEEP')")
            await context.unroute(IMPORT_URL)
            cookie = {"name": "new", "value": "NEW", "domain": ".deepseek.com", "path": "/"}
            if fail_import:
                cookie["sameSite"] = "INVALID"
            material = SessionMaterial([cookie], [{"name": "userToken", "value": "NEW_TOKEN"}])
            if fail_import:
                with pytest.raises(Error):
                    await apply_session(context, material)
            else:
                await apply_session(context, material)
            assert unexpected == []
            assert await page.evaluate("localStorage.getItem('preference')") == "KEEP"
            assert await page.evaluate("localStorage.getItem('userToken')") == (
                "OLD_TOKEN" if fail_import else "NEW_TOKEN"
            )
            cookies = await context.cookies(ORIGIN)
            assert cookies[0]["name"] == ("old" if fail_import else "new")
            assert (await context.cookies("https://example.test"))[0]["value"] == "KEEP"
        finally:
            await browser.close()


@pytest.mark.browser
async def test_import_survives_managed_browser_restart_without_an_export_file(tmp_path):
    destination = tmp_path / "chromium"
    material = SessionMaterial(
        [
            {
                "name": "session",
                "value": "SYNTHETIC_COOKIE",
                "domain": ".deepseek.com",
                "path": "/",
                "expires": int(time.time()) + 3600,
                "httpOnly": True,
                "secure": True,
            }
        ],
        [{"name": "userToken", "value": "SYNTHETIC_TOKEN"}],
    )
    async with async_playwright() as pw:
        for first in (True, False):
            context = await pw.chromium.launch_persistent_context(
                str(destination), headless=True, channel="chromium", **launch_options(pw)
            )
            try:
                if first:
                    await apply_session(context, material)
                else:
                    await context.route(
                        IMPORT_URL, lambda route: route.fulfill(body="<title>Local</title>")
                    )
                    page = await context.new_page()
                    await page.goto(IMPORT_URL)
                    assert (
                        await page.evaluate("localStorage.getItem('userToken')")
                        == "SYNTHETIC_TOKEN"
                    )
                    assert (await context.cookies(ORIGIN))[0]["value"] == "SYNTHETIC_COOKIE"
            finally:
                await context.close()
    assert not list(tmp_path.glob("*.json"))
