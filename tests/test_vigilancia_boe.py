"""Vigilancia del BOE: calidad de las fichas y descartes dudosos."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from oposiciones import views
from oposiciones.cache import Cache
from oposiciones.cli import app
from oposiciones.db import Index
from oposiciones.providers import boe_convocatorias as bc
from oposiciones.runtime import State, _convocatorias_boe, ensure_index


@pytest.mark.parametrize(
    ("titulo", "dudoso"),
    [
        # Fórmula que el filtro no reconoce: así se perdían las de la Universidad de Zaragoza.
        ("Resolución de la Universidad X, por la que se anuncia la convocatoria de proceso "
         "selectivo para ingreso en la Escala de Técnicos.", True),
        ("Resolución del Ayuntamiento de X, por la que se aprueban las bases para la "
         "oposición libre a una plaza de Arquitecto.", True),
        # Descartes explicados por una regla: no se avisa.
        ("Resolución del INAP, por la que se aprueba la relación provisional de personas "
         "admitidas y excluidas del proceso selectivo.", False),
        ("Resolución de la Universidad de Zaragoza, por la que se publica la rectificación del "
         "proceso selectivo para ingreso en la Escala de Idiomas.", False),
        ("Resolución de la Universidad de Alcalá, por la que se convoca concurso de acceso a "
         "plazas de cuerpos docentes universitarios.", False),
        ("Resolución de la Subsecretaría, por la que se convoca la provisión de puesto de "
         "trabajo por el sistema de libre designación.", False),
        # Sin palabras de convocatoria.
        ("Resolución por la que se nombra funcionaria de carrera a doña X.", False),
        # Convocatoria reconocida: no es un descarte.
        ("Resolución del Ayuntamiento de Utebo (Zaragoza), referente a la convocatoria para "
         "proveer una plaza.", False),
    ],
)
def test_descarte_dudoso(titulo, dudoso):
    assert bc.descarte_dudoso({"titulo": titulo}) is dudoso


def _ficha(**cambios: Any) -> dict[str, Any]:
    ficha = {
        "ambito": "LOCAL", "provincia": "ZARAGOZA", "organismo": "Ayuntamiento de Utebo",
        "plazas": {"convocadas": 1}, "plazos": [{"fin": "2026-12-30"}],
        "raw": {"departamento": "ADMINISTRACIÓN LOCAL"},
    }
    ficha.update(cambios)
    return ficha


def test_calidad_cuenta_lo_que_falta():
    registros = [
        _ficha(),
        _ficha(plazas={"convocadas": None}),
        _ficha(plazos=[]),
        _ficha(organismo="Administración Local"),
        # Estatal: el organismo es el departamento y es correcto.
        _ficha(ambito="NACIONAL", provincia="", organismo="Ministerio de Defensa",
               raw={"departamento": "MINISTERIO DE DEFENSA"}),
        _ficha(provincia=""),
        _ficha(ambito="AUTONÓMICO", provincia=""),  # no es local: no cuenta
    ]
    datos = bc.calidad(registros, [{"boe_id": "BOE-A-1", "titulo": "T"}])
    assert datos == {
        "fichas": 7, "sin_plazas": 1, "sin_plazo": 1, "locales_sin_organismo": 1,
        "locales_sin_provincia": 1,
        "descartes_dudosos": [{"boe_id": "BOE-A-1", "titulo": "T"}],
    }


def test_alertas():
    sana = bc.calidad([_ficha() for _ in range(30)], [])
    assert bc.alertas(sana) == []
    rota = bc.calidad([_ficha(plazos=[]) for _ in range(5)] + [_ficha() for _ in range(25)], [])
    (alerta,) = bc.alertas(rota)
    assert alerta.startswith("5 de 30 fichas del BOE sin plazo")
    # Con pocas fichas no se alerta por porcentaje (una sola ya sería el 50 %).
    assert bc.alertas(bc.calidad([_ficha(plazos=[]), _ficha()], [])) == []
    dudosos = [{"boe_id": f"BOE-A-{n}", "titulo": "T"} for n in range(4)]
    (alerta,) = bc.alertas(bc.calidad([], dudosos))
    assert alerta.startswith("4 anuncios del BOE parecen convocatorias")
    assert "BOE-A-0, BOE-A-1, BOE-A-2…" in alerta


def _state(tmp_path: Path) -> State:
    return State(cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data")


def test_convocatorias_boe_calcula_la_calidad(tmp_path: Path, monkeypatch):
    def sincronizar(fetcher, desde, hasta, conocidos, progreso=None, dudosos=None,
                    progreso_dias=None, correcciones=None):
        dudosos.append({"boe_id": "BOE-A-9", "titulo": "por la que se anuncia la convocatoria"})
        return [_ficha(plazos=[])], []

    monkeypatch.setattr("oposiciones.runtime.boe_convocatorias.sincronizar", sincronizar)
    state = _state(tmp_path)
    _convocatorias_boe(state, [], date(2026, 11, 28), date(2026, 12, 5))
    assert state.boe_calidad is not None
    assert state.boe_calidad["sin_plazo"] == 1
    assert state.boe_calidad["descartes_dudosos"][0]["boe_id"] == "BOE-A-9"


def test_actualizar_guarda_la_calidad_y_avisa(tmp_path: Path, monkeypatch, sample_records):
    fetched = _Fetched()
    fetched.parsed = sample_records
    monkeypatch.setattr("oposiciones.runtime.pag.fetch", lambda *a, **k: fetched)

    def sincronizar(fetcher, desde, hasta, conocidos, progreso=None, dudosos=None,
                    progreso_dias=None, correcciones=None):
        dudosos.append({"boe_id": "BOE-A-9", "titulo": "por la que se anuncia la convocatoria"})
        return [], []

    monkeypatch.setattr("oposiciones.runtime.boe_convocatorias.sincronizar", sincronizar)
    state = _state(tmp_path)
    index = ensure_index(state)
    guardada = json.loads(index.meta()["boe_calidad"])
    assert guardada["descartes_dudosos"][0]["boe_id"] == "BOE-A-9"
    assert any("parecen convocatorias" in aviso for aviso in state.warnings)

    # `estado` lo muestra, en JSON y en texto.
    result = CliRunner().invoke(
        app, ["--cache-dir", str(tmp_path / "cache"), "--data-dir", str(tmp_path / "data"),
              "--offline", "estado"],
    )
    assert result.exit_code == 0, result.output
    calidad = json.loads(result.stdout)["calidad_boe"]
    assert calidad["alertas"] and calidad["descartes_dudosos"][0]["boe_id"] == "BOE-A-9"
    texto = views.estado_text(json.loads(result.stdout))
    assert "BOE-A-9" in texto and "ALERTA" in texto


class _Fetched:
    stale = False
    cached = False
    parsed: Any = None

    def ref(self, name: str) -> dict[str, Any]:
        return {"name": name, "cached": False}


def test_estado_sin_calidad_guardada(built_index: Index, tmp_path: Path):
    result = CliRunner().invoke(
        app, ["--cache-dir", str(built_index.path.parent), "--data-dir", str(tmp_path / "data"),
              "--offline", "estado"],
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["calidad_boe"] is None


def test_estado_con_calidad_rota(built_index: Index, tmp_path: Path):
    built_index.set_meta("boe_calidad", "{roto")
    result = CliRunner().invoke(
        app, ["--cache-dir", str(built_index.path.parent), "--data-dir", str(tmp_path / "data"),
              "--offline", "estado"],
    )
    assert json.loads(result.stdout)["calidad_boe"] is None


def test_sincronizar_recoge_los_dudosos(monkeypatch):
    items = [
        {"boe_id": "BOE-A-1", "titulo": "Resolución, por la que se anuncia la convocatoria de "
                                         "proceso selectivo."},
        {"boe_id": "BOE-A-2", "titulo": "Resolución por la que se nombra funcionario."},
    ]
    monkeypatch.setattr(bc.boe, "fetch_sumario", lambda f, d: _Sumario())
    monkeypatch.setattr(bc.boe, "items", lambda s: items)
    dudosos: list[dict[str, Any]] = []
    registros, _ = bc.sincronizar(None, date(2026, 12, 1), date(2026, 12, 1), set(),  # type: ignore[arg-type]
                                  dudosos=dudosos)
    assert registros == [] and [d["boe_id"] for d in dudosos] == ["BOE-A-1"]


class _Sumario:
    parsed = {"sumario": True}
    body = b""
