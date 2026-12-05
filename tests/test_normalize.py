from __future__ import annotations

from datetime import date

from oposiciones.normalize import (
    days_between,
    group_code,
    iso_date,
    norm,
    paginate,
    parse_date,
    parse_plazas,
    plazo_estado,
    search_text,
)


def test_parse_date_formats():
    assert parse_date("04/12/2026") == date(2026, 12, 4)
    assert parse_date("2026-12-04") == date(2026, 12, 4)
    assert parse_date("20261204") == date(2026, 12, 4)
    assert parse_date("") is None
    assert iso_date("04/12/2026") == "2026-12-04"


def test_group_code():
    assert group_code("1") == "A1"
    assert group_code("2") == "A2"
    assert group_code("3") == "C1"
    assert group_code("4") == "C2"
    assert group_code("5") == "SIN"
    assert group_code("0", "Graduado en Educación Secundaria") == "C2"
    assert group_code("0", "Bachillerato o técnico superior") == "C1"
    assert group_code("0", "Grado universitario") == "A1"
    assert group_code("0", "Otra cosa") is None


def test_parse_plazas():
    result = parse_plazas(
        "Convocadas:4 Libres:3 Internas:0 Discapacidad General:1 Discapacidad Intelectual:0"
    )
    assert result == {
        "convocadas": 4,
        "libres": 3,
        "internas": 0,
        "discapacidad_general": 1,
        "discapacidad_intelectual": 0,
    }
    assert parse_plazas("", "7", "6") == {
        "convocadas": 7,
        "libres": 6,
        "internas": None,
        "discapacidad_general": None,
        "discapacidad_intelectual": None,
    }


def test_plazo_estado():
    today = date(2026, 12, 4)
    assert plazo_estado(date(2026, 12, 1), date(2026, 12, 10), today) == "abierto"
    assert plazo_estado(date(2026, 12, 10), date(2026, 12, 20), today) == "proximo"
    assert plazo_estado(date(2026, 11, 1), date(2026, 11, 20), today) == "cerrado"
    assert plazo_estado(None, None, today) == "desconocido"
    assert days_between(date(2026, 12, 10), today) == 6


def test_norm_and_search_text():
    assert norm("  Comunitat Valenciana  ") == "comunitat valenciana"
    assert norm("A Coruña") == "a coruna"
    text = search_text(
        {
            "titulo": "Administrativo",
            "organismo": "Ayuntamiento de Alicante",
            "cuerpo": "OFICIAL",
            "grupo": "ESO",
            "titulacion": "Graduado",
            "observaciones": "",
            "comunidad": "Comunitat Valenciana",
            "provincia": "Alicante",
            "ambito": "LOCAL",
            "via": "INGRESO LIBRE",
            "seleccion": "PERSONAL FUNCIONARIO",
        }
    )
    assert "administrativo" in text
    assert "alicante" in text


def test_paginate():
    assert paginate([1, 2, 3, 4], 1, 2) == [1, 2]
    assert paginate([1, 2, 3, 4], 2, 2) == [3, 4]
