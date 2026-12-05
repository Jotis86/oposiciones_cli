from __future__ import annotations

import json
from pathlib import Path

from oposiciones.providers import boe

FIXTURES = Path(__file__).parent / "fixtures"


def test_extract_boe_id():
    assert boe.extract_boe_id("https://www.boe.es/boe/dias/2026/12/04/pdfs/BOE-A-2026-25516.pdf") == (
        "BOE-A-2026-25516"
    )
    assert boe.extract_boe_id("no hay id") is None


def test_items():
    payload = json.loads((FIXTURES / "boe_sumario.json").read_text("utf-8"))
    items = boe.items(payload)
    assert len(items) == 1
    assert items[0]["boe_id"] == "BOE-A-2026-25516"
    assert items[0]["departamento"] == "ADMINISTRACIÓN LOCAL"
    assert items[0]["url_xml"].endswith("BOE-A-2026-25516")


def test_parse_sumario():
    payload = boe.parse_sumario((FIXTURES / "boe_sumario.json").read_bytes())
    assert payload["status"]["code"] == "200"


def test_parse_document():
    document = boe.parse_document((FIXTURES / "boe_document.xml").read_bytes())
    assert document["boe_id"] == "BOE-A-2026-25516"
    assert document["organismo"] == "ADMINISTRACIÓN LOCAL"
    assert document["fecha_publicacion"] == "2026-12-04"
    assert "Cuatro plazas" in document["texto"]
    assert document["notas"]
