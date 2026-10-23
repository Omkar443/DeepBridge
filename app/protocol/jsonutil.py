"""Reject ambiguous duplicate keys and non-JSON NaN/Infinity in executable tool data."""

import json


def strict_loads(text: str):
    def constant(_value):
        raise ValueError("Non-finite JSON number")

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    result = json.loads(text, parse_constant=constant, object_pairs_hook=pairs)
    pending = [result]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            item.encode("utf-8")  # Lone UTF-16 surrogates cannot be serialized as valid UTF-8.
        elif isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return result
