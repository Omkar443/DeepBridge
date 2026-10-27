"""Leased cleanup worker. The running native owner admits and services each phase."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.cli.chat_cleanup import execute  # noqa: E402


def phase(name, token=None):
    print(json.dumps({"phase": name, "token": token}), flush=True)
    reply = json.loads(sys.stdin.readline(262145))
    if reply.get("ok") is not True:
        raise ValueError("Native cleanup phase was not confirmed; inspect the receipt")
    return reply.get("value")


def main():
    options = json.loads(sys.stdin.readline(262145))
    result = execute(
        options["directory"],
        options["session_root"],
        options["archive_root"],
        lambda token: phase("gateway", token),
        metadata=lambda name: phase(name),
        request_name=options["request_name"],
    )
    print(json.dumps({"result": result}), flush=True)


if __name__ == "__main__":
    main()
