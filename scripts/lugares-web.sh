#!/usr/bin/env bash
# Copia de `geografia.lugares()` que usan los tests de la web (`web/tests/lugares.json`).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
PYTHONPATH=src .venv/bin/python -c '
import json; from oposiciones.geografia import lugares
print(json.dumps(lugares(), ensure_ascii=False, indent=1))' > web/tests/lugares.json
