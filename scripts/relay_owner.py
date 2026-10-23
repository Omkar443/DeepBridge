"""Bootstrap the Windows-owned WSL relay supervisor."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.cli.relay_owner import main

if __name__ == "__main__":
    raise SystemExit(main())
