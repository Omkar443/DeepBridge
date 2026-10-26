"""Read-only Firefox profile discovery; never returns authentication values."""

import configparser
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path


def discover_firefox_profile(root: Path | None = None) -> Path:
    if root is None:
        if sys.platform == "win32":
            appdata = os.environ.get("APPDATA")
            if not appdata:
                raise RuntimeError("Firefox profile location is unavailable; use an explicit path.")
            root = Path(appdata) / "Mozilla/Firefox"
        elif sys.platform == "darwin":
            root = Path.home() / "Library/Application Support/Firefox"
        else:
            root = Path.home() / ".mozilla/firefox"
    root = root.expanduser().resolve()
    profiles = configparser.ConfigParser(interpolation=None)
    try:
        with (root / "profiles.ini").open(encoding="utf-8-sig") as source:
            profiles.read_file(source)
        if len(profiles.sections()) > 128:
            raise ValueError("Too many profiles")
        defaults = {
            (root / profiles[section]["Default"]).resolve()
            for section in profiles.sections()
            if section.startswith("Install") and profiles[section].get("Default")
        }
        candidates = {}
        for section in profiles.sections():
            if not section.startswith("Profile"):
                continue
            record = profiles[section]
            path = Path(record.get("Path", ""))
            if not record.get("Path"):
                continue
            profile = ((root / path) if record.get("IsRelative") == "1" else path).resolve()
            local = profile / "storage/default/https+++chat.deepseek.com/ls/data.sqlite"
            if (
                not (profile / "cookies.sqlite").is_file()
                or not local.is_file()
                or not local.resolve().is_relative_to(profile)
            ):
                continue
            try:
                with closing(
                    sqlite3.connect(local.as_uri() + "?mode=ro", uri=True, timeout=1)
                ) as db:
                    db.execute("PRAGMA query_only=ON")
                    has_login = db.execute(
                        "SELECT EXISTS(SELECT 1 FROM data WHERE key=? AND length(value)>0)",
                        ("userToken",),
                    ).fetchone()[0]
            except sqlite3.Error:
                continue
            if has_login:
                candidates[profile] = record.get("Default") == "1" or profile in defaults
    except (OSError, ValueError, configparser.Error):
        raise RuntimeError(
            "Firefox profiles could not be discovered. Use --import-firefox with a profile path."
        ) from None
    preferred = [path for path, default in candidates.items() if default]
    if len(preferred) == 1:
        return preferred[0]
    if len(candidates) == 1:
        return next(iter(candidates))
    if not candidates:
        raise RuntimeError(
            "No saved DeepSeek login was found in Firefox. Sign in there first, "
            "or use --import-firefox with a profile path."
        )
    raise RuntimeError(
        "Several Firefox profiles have DeepSeek logins. Use --import-firefox with "
        "the intended profile path; no session was changed."
    )
