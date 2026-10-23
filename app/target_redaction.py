"""Mask credential-bearing HTML fields while preserving unrelated markup and values."""

import re
from html.parser import HTMLParser

KEY = re.compile(
    r"(?i)(?:password|passwd|authorization|csrf|xsrf|token|secret|api[_-]?key|session|sid)"
)


def redact_markup(text):
    if not re.search(r"(?i)<(?:input|meta|textarea)\b", text):
        return text
    lines = [0]
    for match in re.finditer("\n", text):
        lines.append(match.end())
    edits = []

    class Scrub(HTMLParser):
        textarea = None

        def absolute_position(self):
            line, column = self.getpos()
            return lines[line - 1] + column

        def handle_starttag(self, tag, attributes):
            attrs = dict(attributes)
            raw = self.get_starttag_text()
            sensitive = (attrs.get("type") or "").lower() == "password" or bool(
                KEY.search(attrs.get("name") or attrs.get("id") or attrs.get("property") or "")
            )
            if tag not in {"input", "meta", "textarea"} or not sensitive:
                return
            name = "content" if tag == "meta" else "value"
            pattern = rf"(?i)((?<![\w:-]){name}\s*=\s*)(?:\"[^\"]*\"|'[^']*'|[^\s>]+)"
            safe = re.sub(pattern, lambda m: m.group(1) + '"[REDACTED]"', raw)
            if safe != raw:
                edits.append((self.absolute_position(), self.absolute_position() + len(raw), safe))
            if tag == "textarea":
                self.textarea = self.absolute_position() + len(raw)

        def handle_startendtag(self, tag, attrs):
            self.handle_starttag(tag, attrs)

        def handle_endtag(self, tag):
            if tag == "textarea" and self.textarea is not None:
                edits.append((self.textarea, self.absolute_position(), "[REDACTED]"))
                self.textarea = None

    parser = Scrub(convert_charrefs=False)
    try:
        parser.feed(text)
        parser.close()
    finally:
        if parser.textarea is not None:
            edits.append((parser.textarea, len(text), "[REDACTED]"))
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    return text
