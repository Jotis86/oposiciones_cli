from __future__ import annotations

from datetime import date

import pytest

from oposiciones.errors import ApiChangedError
from oposiciones.providers import pag


def test_parse_sample(sample_xml: bytes):
    records = pag.parse(sample_xml, base=date(2026, 12, 4))
    assert len(records) == 4

    first = records[0]
    assert first["referencia"] == "1001"
    assert first["titulo"] == "Oficial/a de Vías Públicas y Obras"
    assert first["organismo"] == "Ayuntamiento de Alicante/Alacant"
    assert first["provincia"] == "ALICANTE"
    assert first["grupo_codigo"] == "C2"
    assert first["plazas"]["convocadas"] == 4
    assert first["plazas"]["discapacidad_general"] == 1
    assert first["boe_id"] == "BOE-A-2026-25516"
    assert first["estado"] == "proximo"
    assert first["cierre"] == "2027-01-07"
    assert len(first["plazos"]) == 1

    third = records[2]
    assert third["referencia"] == "1003"
    assert len(third["plazos"]) == 2
    assert third["estado"] == "abierto"
    assert third["cierre"] == "2026-12-09"

    fourth = records[3]
    assert fourth["tipo"] == "BOLSA"


def test_parse_removes_control_characters(sample_xml: bytes):
    dirty = sample_xml.replace(b"Oficial/a", b"Ofi\x02cial/a")
    records = pag.parse(dirty, base=date(2026, 12, 4))
    assert records[0]["titulo"] == "Oficial/a de Vías Públicas y Obras"


def test_parse_invalid_xml():
    with pytest.raises(ApiChangedError):
        pag.parse(b"<html>no es pag</html>")


def test_compact(sample_records):
    data = pag.compact(sample_records[0])
    assert data["referencia"] == "1001"
    assert data["plazas"] == 4
    assert "raw" not in data
