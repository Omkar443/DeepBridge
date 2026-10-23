"""Decode a leading envelope content string incrementally; tools stay withheld until validation."""

import re

from app.errors import GatewayError

PREFIX = re.compile(r'^\s*(?:```(?:json)?[ \t]*\r?\n)?\{\s*"content"\s*:\s*"')
ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}


class ContentStream:
    def __init__(self):
        self.pending = ""
        self.started = self.finished = self.fallback = False
        self.parts = []

    @property
    def emitted(self):
        return "".join(self.parts)

    def feed(self, delta: str) -> str:
        if self.finished or self.fallback:
            return ""
        self.pending += delta
        if not self.started:
            match = PREFIX.match(self.pending)
            if not match:
                if len(self.pending) > 256:
                    self.fallback = True
                    self.pending = ""
                return ""
            self.started = True
            self.pending = self.pending[match.end() :]
        output = []
        index = 0
        try:
            while index < len(self.pending):
                char = self.pending[index]
                if char == '"':
                    self.finished = True
                    index = len(self.pending)
                    break
                if char != "\\":
                    if ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF:
                        raise ValueError
                    output.append(char)
                    index += 1
                    continue
                if len(self.pending) - index < 2:
                    break
                escape = self.pending[index + 1]
                if escape in ESCAPES:
                    output.append(ESCAPES[escape])
                    index += 2
                    continue
                if escape != "u":
                    raise ValueError
                if len(self.pending) - index < 6:
                    break
                code = int(self.pending[index + 2 : index + 6], 16)
                size = 6
                if 0xD800 <= code <= 0xDBFF:
                    if len(self.pending) - index < 12:
                        break
                    if self.pending[index + 6 : index + 8] != "\\u":
                        raise ValueError
                    low = int(self.pending[index + 8 : index + 12], 16)
                    if not 0xDC00 <= low <= 0xDFFF:
                        raise ValueError
                    code = 0x10000 + ((code - 0xD800) << 10) + low - 0xDC00
                    size = 12
                elif 0xDC00 <= code <= 0xDFFF:
                    raise ValueError
                output.append(chr(code))
                index += size
        except ValueError:
            raise GatewayError(
                "invalid_tool_response", "Invalid streamed JSON content.", 502
            ) from None
        self.pending = self.pending[index:]
        text = "".join(output)
        if text:
            self.parts.append(text)
        return text
