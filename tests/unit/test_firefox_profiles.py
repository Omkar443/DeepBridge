import hashlib
import sqlite3

import pytest

from app.cli.firefox_profiles import discover_firefox_profile


def make_profile(root, name, token=True):
    profile = root / name
    local = profile / "storage/default/https+++chat.deepseek.com/ls/data.sqlite"
    local.parent.mkdir(parents=True)
    (profile / "cookies.sqlite").touch()
    with sqlite3.connect(local) as db:
        db.execute("CREATE TABLE data(key TEXT,value BLOB)")
        if token:
            db.execute("INSERT INTO data VALUES('userToken',?)", (b"SYNTHETIC_AUTH",))
    return profile.resolve()


def test_discovery_prefers_install_default_without_modifying_profiles(tmp_path):
    default = make_profile(tmp_path, "primary")
    make_profile(tmp_path, "secondary")
    (tmp_path / "profiles.ini").write_text(
        "[InstallABC]\nDefault=primary\n[Profile0]\nPath=primary\nIsRelative=1\n"
        "[Profile1]\nPath=secondary\nIsRelative=1\n"
    )
    files = list(tmp_path.rglob("*sqlite")) + [tmp_path / "profiles.ini"]
    before = {path: hashlib.sha256(path.read_bytes()).digest() for path in files}
    assert discover_firefox_profile(tmp_path) == default
    assert before == {path: hashlib.sha256(path.read_bytes()).digest() for path in files}


def test_discovery_uses_only_profile_with_saved_login(tmp_path):
    make_profile(tmp_path, "logged-out", token=False)
    expected = make_profile(tmp_path, "logged-in")
    (tmp_path / "profiles.ini").write_text(
        "[Profile0]\nPath=logged-out\nIsRelative=1\nDefault=1\n"
        "[Profile1]\nPath=logged-in\nIsRelative=1\n"
    )
    assert discover_firefox_profile(tmp_path) == expected


def test_discovery_refuses_ambiguous_accounts(tmp_path):
    make_profile(tmp_path, "first")
    make_profile(tmp_path, "second")
    (tmp_path / "profiles.ini").write_text(
        "[Profile0]\nPath=first\nIsRelative=1\n[Profile1]\nPath=second\nIsRelative=1\n"
    )
    with pytest.raises(RuntimeError, match="Several Firefox profiles"):
        discover_firefox_profile(tmp_path)


def test_discovery_handles_missing_profile_configuration(tmp_path):
    with pytest.raises(RuntimeError, match="could not be discovered"):
        discover_firefox_profile(tmp_path)


def test_discovery_does_not_mistake_site_cache_for_login(tmp_path):
    make_profile(tmp_path, "primary", token=False)
    (tmp_path / "profiles.ini").write_text("[Profile0]\nPath=primary\nIsRelative=1\n")
    with pytest.raises(RuntimeError, match="No saved DeepSeek login"):
        discover_firefox_profile(tmp_path)
