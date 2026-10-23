import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.cli.deepbridge_windows import main

raise SystemExit(main())
