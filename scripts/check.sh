#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
./scripts/fix-venv.sh
uv run --no-sync ruff check .
uv run --no-sync mypy src/oposiciones
uv run --no-sync pytest --cov=oposiciones --cov-report=term-missing
