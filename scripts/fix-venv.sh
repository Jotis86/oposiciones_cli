#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
for pth in "$ROOT"/.venv/lib/python*/site-packages/oposiciones_cli.pth; do
  if [[ -f "$pth" ]]; then
    chflags nohidden "$pth" 2>/dev/null || true
  fi
done
echo "Entorno revisado. Usa ./scripts/run.sh o uv run --no-sync."
