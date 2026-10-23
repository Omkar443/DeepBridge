"""Canonical target scope and credential-safe model output."""

import re
from urllib.parse import quote, quote_plus, unquote, urlsplit, urlunsplit

from app.errors import GatewayError
from app.target_redaction import redact_markup

SECRET = re.compile(
    r"(?i)([\"']?(?:authorization|cookie|set-cookie|password|passwd|access_token|"
    r"refresh_token|id_token|token|api_key|apikey|client_secret|secret|csrf_token|"
    r"xsrf_token|session(?:id)?|sid)[\"']?\s*[:=]\s*)"
    r"(?:\"[^\"]*\"|'[^']*'|(?:Bearer|Basic)\s+[^\s,;<\"'&}\]]+|"
    r"\[REDACTED\]|[^\s,;<\"'&}\]]+)"
)
CONSEQUENTIAL_GET = re.compile(
    r"(?i)/(?:logout|signout|sign-out|delete|remove|reset|unsubscribe|purchase|checkout|"
    r"transfer|revoke)(?:/|\?|$)|[?&](?:action|do|method)=(?:delete|remove|reset|revoke|logout)"
)


def consequential_get(path: str) -> bool:
    return bool(CONSEQUENTIAL_GET.search(unquote(path)))


def redact(text: str, secrets=()) -> str:
    text = redact_markup(text)
    for secret in sorted(set(secrets), key=len, reverse=True):
        if len(secret) >= 8:
            for encoded in {secret, quote(secret, safe=""), quote_plus(secret, safe="")}:
                text = text.replace(encoded, "[REDACTED]")
        elif secret and text == secret:
            text = "[REDACTED]"

    def replace(match):
        prefix = match.group(1)
        value = match.group(0)[len(prefix) :]
        if value == "[REDACTED]":
            return match.group(0)
        # Preserve JSON/string structure and business identifiers. Short cookie
        # values such as "en" or "1" must not replace ordinary prose/numbers.
        if value.startswith(('"', "'")):
            return prefix + value[0] + "[REDACTED]" + value[0]
        if prefix.lstrip().startswith('"'):
            return prefix + '"[REDACTED]"'
        return prefix + "[REDACTED]"

    return SECRET.sub(replace, text)


def evidence_url(url: str, secrets=()) -> str:
    """Keep meaningful query parameters; mask credential parameters and fragments."""
    parts = urlsplit(url)
    query = []
    for item in parts.query.split("&") if parts.query else []:
        name, separator, value = item.partition("=")
        decoded = unquote(name).lower().replace("-", "_")
        sensitive = bool(
            re.fullmatch(
                r"(?:access_token|refresh_token|id_token|token|password|passwd|"
                r"authorization|api_key|apikey|client_secret|secret|csrf_token|xsrf_token|session|sid)",
                decoded,
            )
        )
        if decoded == "code" and re.search(r"(?i)(?:oauth|callback|authorize)", parts.path):
            sensitive = True
        query.append(name + separator + ("[REDACTED]" if sensitive else redact(value, secrets)))
    return redact(
        urlunsplit((parts.scheme, parts.netloc, parts.path, "&".join(query), "")), secrets
    )


def target_origin(url: str) -> str:
    try:
        parts = urlsplit(url)
        port = parts.port
        host = parts.hostname
        if (
            parts.scheme not in {"http", "https"}
            or not host
            or parts.username is not None
            or parts.password is not None
            or parts.fragment
            or any(ord(c) < 33 or c == "\\" for c in url)
            or "%" in parts.netloc
            or (parts.scheme == "http" and host not in {"127.0.0.1", "localhost"})
        ):
            raise ValueError
        host = host.encode("idna").decode().lower()
    except (ValueError, UnicodeError) as exc:
        raise GatewayError("invalid_request_error", "Invalid HTTPS target URL.", 400) from exc
    authority = f"[{host}]" if ":" in host else host
    if port is not None and port != (443 if parts.scheme == "https" else 80):
        authority += f":{port}"
    return f"{parts.scheme}://{authority}"


def canonical_path(path: str) -> str:
    # Reject ambiguous encodings instead of guessing how a proxy/app decodes them.
    if (
        not path.startswith("/")
        or path.startswith("//")
        or len(path) > 2048
        or any(ord(c) < 33 or c == "\\" for c in path)
        or "#" in path
    ):
        raise GatewayError("invalid_request_error", "Invalid target path.", 400)
    pathname = urlsplit(path).path
    decoded = unquote(pathname)
    if (
        "%" in decoded
        or "\\" in decoded
        or ";" in decoded
        or "//" in decoded
        or any(ord(c) < 33 for c in decoded)
        or any(piece in {".", ".."} for piece in decoded.split("/"))
    ):
        raise GatewayError("invalid_request_error", "Ambiguous target path is not allowed.", 400)
    return decoded.rstrip("/") or "/"


def scope_paths(paths) -> tuple[str, ...]:
    if not paths or len(paths) > 32:
        raise GatewayError("invalid_request_error", "Provide 1–32 scope paths.", 400)
    if any("?" in path or "%" in path for path in paths):
        raise GatewayError("invalid_request_error", "Scope paths must be plain paths.", 400)
    return tuple(sorted({canonical_path(path) for path in paths}))


def within_scope(path: str, prefixes: tuple[str, ...]) -> bool:
    pathname = canonical_path(path)
    return any(p == "/" or pathname == p or pathname.startswith(p + "/") for p in prefixes)


def scoped_url(origin: str, path: str) -> str:
    canonical_path(path)
    return origin + path


def public_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
