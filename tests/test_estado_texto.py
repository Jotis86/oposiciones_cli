"""`estado --format text`: secciones legibles en lugar del JSON."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import typer
from typer.testing import CliRunner

from oposiciones import views
from oposiciones.cli import app
from oposiciones.commands import common
from oposiciones.db import Index
from oposiciones.errors import UsageError

runner = CliRunner()

BASE = {
    "version": "0.1.0",
    "python": "3.12.8",
    "cache_dir": "/c",
    "data_dir": "/d",
    "index_path": "/c/index.db",
    "index_existe": True,
    "index_registros": 10114,
    "index_ultima_sync": "2026-12-05T13:59:40+0100",
    "boe_desde": "2026-11-28",
    "cobertura_boe": "7 de 45 días",
    "offline": False,
    "actualizacion_diaria": {"programado": False},
    "pdf": True,
    "mcp": False,
}


def test_estado_texto_basico():
    texto = views.render_payload(BASE, "text")
    assert "10.114 convocatorias" in texto
    assert "cobertura: 7 de 45 días" in texto
    assert "desde: 2026-11-28" in texto
    assert "no programada" in texto
    assert "pdf sí, mcp no" in texto
    assert "modo offline" not in texto
    assert not texto.lstrip().startswith("{")


def test_estado_table_usa_la_misma_vista():
    assert views.render_payload(BASE, "table") == views.render_payload(BASE, "text")


def test_estado_texto_completo():
    payload = {
        **BASE,
        "offline": True,
        "actualizacion_diaria": {"programado": True, "hora": "07:30"},
        "auditoria": {"provincia": {"vacios": 6195, "porcentaje": 61.3}},
        "fuentes": {
            "pag": {"ok": True, "status": 200, "cached": True},
            "boe": {"ok": True, "fecha": "2026-12-05", "items_2b": 30, "cached": False},
            "otra": {"ok": False, "error": "TimeoutError"},
        },
    }
    texto = views.estado_text(payload)
    assert "programada a las 07:30" in texto
    assert "modo offline" in texto
    assert "6.195" in texto and "(61,3 %)" in texto
    assert "PAG: ok (caché)" in texto
    assert "BOE: ok · sumario del 2026-12-05, 30 anuncios" in texto
    assert "OTRA: FALLA (TimeoutError)" in texto


def test_estado_texto_sin_indice():
    payload = {**BASE, "index_existe": False, "boe_desde": None,
               "cobertura_boe": "sin datos del BOE"}
    texto = views.estado_text(payload)
    assert "no existe todavía" in texto
    assert "desde:" not in texto


def test_estado_json_no_cambia():
    assert json.loads(views.render_payload(BASE, "json")) == BASE


def test_estado_cli_format_text(built_index, tmp_path: Path):
    for args in (["estado", "--format", "text"], ["--format", "text", "estado"]):
        result = runner.invoke(
            app,
            ["--cache-dir", str(built_index.path.parent), "--data-dir",
             str(tmp_path / "data"), "--offline", *args],
        )
        assert result.exit_code == 0, result.output
        assert "Índice:" in result.output
        assert "cobertura:" in result.output


# --- utilidades de commands/common.py ---


def test_apply_output_valida():
    state = SimpleNamespace(output_format="json", fields=None, page=1)
    common.apply_output(state, "csv", "titulo", 2)
    assert (state.output_format, state.fields, state.page) == ("csv", "titulo", 2)
    with pytest.raises(typer.Exit):
        common.apply_output(state, "xml", None, 1)
    with pytest.raises(typer.Exit):
        common.apply_output(state, None, None, 0)


@pytest.mark.parametrize(
    ("incluir", "tipo", "esperado"),
    [
        (False, None, "convocatoria"),
        (True, None, "todas"),
        (False, "Convocatorias", "convocatoria"),
        (False, "bolsas", "bolsa"),
        (False, "todo", "todas"),
    ],
)
def test_tipo_filter(incluir, tipo, esperado):
    assert common.tipo_filter(incluir, tipo) == esperado


def test_tipo_filter_invalido():
    with pytest.raises(UsageError):
        common.tipo_filter(False, "otra")


def test_source_info(built_index: Index):
    index = built_index
    assert common.source_info(index)["name"] == "test"
    index.set_meta("source", "{roto")
    assert "PAG" in common.source_info(index)["name"]
    index.set_meta("source", "")
    assert "PAG" in common.source_info(index)["name"]


def test_limit_offset():
    assert common.limit_offset(SimpleNamespace(page=3), 20) == 40
    assert common.limit_offset(SimpleNamespace(page=1), 20) == 0
