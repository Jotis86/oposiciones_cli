from __future__ import annotations

from oposiciones import views


def test_plain_values():
    assert views._plain(True) == "sí"
    assert views._plain(None) == ""
    assert views._plain({"a": 1}) == '{"a":1}'


def test_shape_tables():
    plazos = {
        "plazos": [
            {
                "referencia": "1",
                "titulo": "X",
                "organismo": "Y",
                "comunidad": "Z",
                "inicio": "2026-12-01",
                "fin": "2026-12-10",
                "dias_restantes": 6,
                "plazas": 2,
            }
        ]
    }
    assert "2026-12-01" in views.render_payload(plazos, "table", color=False)

    eventos = {
        "eventos": [
            {
                "fecha": "2026-12-10",
                "referencia": "1",
                "titulo": "X",
                "organismo": "Y",
                "comunidad": "Z",
                "grupo_codigo": "C1",
                "plazas": 2,
            }
        ]
    }
    assert "2026-12-10" in views.render_payload(eventos, "table", color=False)

    filas = {"filas": [{"clave": "MADRID", "convocatorias": 2, "plazas": 5}]}
    assert "MADRID" in views.render_payload(filas, "table", color=False)

    diffs = {
        "diferencias": [{"campo": "titulo", "a": "A", "b": "B"}],
    }
    assert "titulo" in views.render_payload(diffs, "table", color=False)


def test_text_non_detail():
    text = views.render_payload({"a": 1}, "text")
    assert '"a": 1' in text


def test_empty_table():
    assert views.render_payload({"convocatorias": []}, "table") == "Sin resultados."


def test_terminal_width():
    assert views.terminal_width() > 0
