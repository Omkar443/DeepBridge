"""Run with the gateway's Windows virtualenv; no server lifecycle changes."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.maintenance.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
