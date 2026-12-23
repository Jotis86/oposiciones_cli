#!/usr/bin/env bash
# Copias de `geografia.lugares()` y `niveles.para_web()` que usan los tests de la web
# (`web/tests/lugares.json` y `web/tests/estudios.json`).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
PYTHONPATH=src .venv/bin/python -c '
import json; from oposiciones.geografia import lugares
print(json.dumps(lugares(), ensure_ascii=False, indent=1))' > web/tests/lugares.json
PYTHONPATH=src .venv/bin/python -c '
import json; from oposiciones.niveles import para_web
print(json.dumps(para_web(), ensure_ascii=False, indent=1))' > web/tests/estudios.json
