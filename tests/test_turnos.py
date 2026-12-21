"""Plazas por turno, grupo en la promoción interna y plazos sin fecha en los anuncios del BOE."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from oposiciones import web
from oposiciones.db import refresh_states
from oposiciones.providers import boe_convocatorias as bc

PUBLICADO = date(2026, 12, 17)
PLAZO = (
    "El plazo de presentación de solicitudes será de diez días hábiles a contar desde el "
    "siguiente al de la publicación de esta resolución en el «Boletín Oficial del Estado»."
)


def _registro(*parrafos: str, titulo: str = "", tablas: list[dict[str, Any]] | None = None) -> Any:
    documento = {"texto": "\n\n".join(parrafos), "tablas": tablas or [], "titulo": titulo}
    return bc.registro({"boe_id": "BOE-A-2026-1", "titulo": titulo}, documento, PUBLICADO)


def _tabla(contexto: str, cabecera: list[str], *filas: list[str]) -> dict[str, Any]:
    return {"titulo": "", "contexto": contexto, "cabecera": cabecera, "filas": list(filas)}


def _bombero(cuantas: str, turno: str) -> str:
    return f"{cuantas} plazas de Bombero/a, por el sistema de concurso, en {turno}."


def test_turnos_de_un_anuncio_local():
    """Caso real: «140 plazas de bombero» eran 93 libres y 47 de movilidad."""
    r = _registro(
        _bombero("Cuarenta y siete", "turno de movilidad"),
        _bombero("Noventa y tres", "turno libre"), PLAZO,
    )
    assert (r["plazas"]["convocadas"], r["plazas"]["libres"], r["plazas"]["internas"]) == (140, 93, 0)
    detalle = web.ficha(refresh_states(r, PUBLICADO))["plazas_detalle"]
    assert detalle["movilidad"] == 47


@pytest.mark.parametrize(("turno", "clave"), [
    ("turno libre", "libres"),
    ("turno de acceso libre", "libres"),
    ("turno de promoción interna", "internas"),
    ("turno reservado a personas con discapacidad", "discapacidad_general"),
    ("turno reservado a personas con discapacidad intelectual", "discapacidad_intelectual"),
])
def test_cada_turno(turno, clave):
    plazas = _registro(_bombero("Dos", turno), PLAZO)["plazas"]
    assert {k: v for k, v in plazas.items() if v} == {"convocadas": 2, clave: 2}


def test_si_falta_el_turno_de_alguna_plaza_no_se_reparte():
    r = _registro(_bombero("Dos", "turno libre"), "Tres plazas de Peón, por concurso.", PLAZO)
    assert r["plazas"]["convocadas"] == 5
    assert r["plazas"]["libres"] is None


def test_turnos_de_las_tablas_estatales():
    cabecera = ["Acceso general", "Discapacidad", "Total"]
    tablas = [
        _tabla("Turno libre Número de plazas convocadas", cabecera, ["66", "6", "72"]),
        _tabla("Promoción interna Número de plazas convocadas", cabecera, ["23", "2", "25"]),
    ]
    r = _registro("Texto.", tablas=tablas)
    assert r["plazas"] == {
        "convocadas": 97, "libres": 66, "internas": 25, "discapacidad_general": 6,
        "discapacidad_intelectual": 0,
    }
    assert r["via"] == "Acceso libre y promoción interna"
    # Una columna que no cuadra con el total: se da el total, no el reparto.
    raras = [_tabla("Turno libre", ["Acceso general", "Otras", "Total"], ["10", "5", "15"])]
    assert _registro("Texto.", tablas=raras)["plazas"]["libres"] is None


def test_convocatoria_docente_con_fechas_y_tabla_de_especialidades():
    """Caso real: secundaria de la Comunitat Valenciana no salía por no leer su plazo."""
    tabla = _tabla(
        "A. Cuerpo de profesores:",
        ["Código", "Especialidad", "Libres", "Reserva discapacidad", "Plazas"],
        ["Tipo I", "Tipo II"], ["201", "Filosofía.", "31", "1", "2", "34"],
        ["Total.", "31", "1", "2", "34"], ["3"],
    )
    r = _registro(
        "Que el plazo de presentación de las solicitudes será del día 15 de diciembre de 2026 "
        "hasta el 29 de diciembre de 2026, ambos inclusive.", tablas=[tabla],
    )
    assert (r["plazos"][0]["inicio"], r["plazos"][0]["fin"]) == ("2026-12-15", "2026-12-29")
    assert (r["plazas"]["convocadas"], r["plazas"]["libres"]) == (34, 31)
    assert r["plazas"]["discapacidad_general"] == 3


ORIGEN = "a) De los cuerpos o escalas de la Administración General del Estado del {}."


@pytest.mark.parametrize(("origen", "grupo"), [
    ("subgrupo A2", "A1"),
    ("grupo B y del subgrupo C1", "A2"),
    ("subgrupo C2", "C1"),
])
def test_el_grupo_de_origen_no_es_el_de_la_plaza(origen, grupo):
    r = _registro(ORIGEN.format(origen), PLAZO)
    assert (r["grupo_codigo"], r["raw"]["grupo_origen"]) == (grupo, "promocion")


def test_el_grupo_declarado_manda_y_la_promocion_horizontal_no_se_deduce():
    declarado = _registro("Plazas de la Escala Técnica, subgrupo A2.", ORIGEN.format("subgrupo A2"))
    assert (declarado["grupo_codigo"], declarado["raw"]["grupo_origen"]) == ("A2", "anuncio")
    horizontal = _registro("Promoción interna horizontal.", ORIGEN.format("subgrupo A2"))
    assert horizontal["grupo_codigo"] is None


def test_sin_fecha_de_cierre_se_guarda_lo_que_dice_el_anuncio():
    frase = (
        "El plazo de presentación de solicitudes será de veinte días hábiles a contar desde el "
        "siguiente al de la publicación en el «Diari Oficial de la Generalitat de Catalunya»."
    )
    ficha = web.ficha(refresh_states(_registro(_bombero("Dos", "turno libre"), frase), PUBLICADO))
    assert (ficha["estado"], ficha["cierre"]) == ("desconocido", None)
    assert ficha["plazo_segun_anuncio"] == frase
    con_fecha = web.ficha(refresh_states(_registro(PLAZO), PUBLICADO))
    assert con_fecha["plazo_segun_anuncio"] is None
