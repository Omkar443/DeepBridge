#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(uname -s)" == Linux ]] || { echo 'Run this script inside WSL2 Ubuntu/Linux.'; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'
gateway_venv="${VENV_DIR:-.venv}"
python3 -m venv "$gateway_venv" || { echo 'Install python3-venv with apt, then retry.'; exit 1; }
"$gateway_venv/bin/python" -m pip install --upgrade pip setuptools wheel
"$gateway_venv/bin/python" -m pip install -c requirements.lock -e '.[dev]'
"$gateway_venv/bin/python" -m playwright install --with-deps chromium
mkdir -p .data/browser-profile .debug
chmod 700 .data .data/browser-profile .debug
printf '%s\n' "Next: source $gateway_venv/bin/activate" 'cp .env.example .env' 'make login' \
  'python scripts/proof_ui.py --response-selector "YOUR_VERIFIED_SELECTOR"' 'make dev'
