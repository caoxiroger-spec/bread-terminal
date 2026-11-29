#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [ -x "$ROOT/backend/.venv/bin/python" ]; then
  exec "$ROOT/backend/.venv/bin/python" "$ROOT/mac-start/supervise.py"
fi
if command -v python3.12 >/dev/null 2>&1; then
  exec python3.12 "$ROOT/mac-start/supervise.py"
fi
exec python3 "$ROOT/mac-start/supervise.py"
