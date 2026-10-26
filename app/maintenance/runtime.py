"""Inspect the current interpreter, without launching profiles or installing packages."""

import importlib.metadata
import platform
import re
import sys

PACKAGES = ("playwright", "fastapi", "uvicorn", "pydantic-settings", "httpx", "jsonschema")


def runtime_versions():
    versions = {}
    for name in PACKAGES:
        try:
            value = importlib.metadata.version(name)
            versions[name] = value if re.fullmatch(r"[0-9A-Za-z.+-]{1,64}", value) else None
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return {
        "python": platform.python_version(),
        "python_supported": sys.version_info >= (3, 11),
        "packages": versions,
        "gateway_dependencies_present": all(versions.values()),
    }
