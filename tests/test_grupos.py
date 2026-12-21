"""Grupo que fijan las leyes autonómicas, el título de la profesión o la tasa de examen."""

from __future__ import annotations

from datetime import date

import pytest

from oposiciones.providers import boe_convocatorias as bc
from oposiciones.providers import grupos

POLICIA = "Policía Local y sus auxiliares"


@pytest.mark.parametrize(
    ("puesto", "comunidad", "clase", "grupo"),
    [
        ("Agente de la Policía Local", "CATALUÑA", POLICIA, "C1"),
        ("Caporal/a de la Policia local", "CATALUÑA", POLICIA, "C1"),
        ("Cabo en la Guardia Urbana", "CATALUÑA", POLICIA, "C1"),
        # La misma categoría cambia de grupo según la comunidad.
        ("Oficial de Policía Local", "MADRID, COMUNIDAD DE", POLICIA, "C1"),
        ("Oficial de Policía Local", "COMUNITAT VALENCIANA", POLICIA, "B"),
        ("Subinspector o Subinspectora", "ANDALUCÍA", POLICIA, "A2"),
        ("Subinspector/a de Policía Local", "MURCIA, REGIÓN DE", None, "B"),
        ("Subinspector/a de Policía Local", "ASTURIAS, PRINCIPADO DE", POLICIA, "C1"),
        ("Comisario/a Principal de la Policía Municipal", "MADRID, COMUNIDAD DE", POLICIA, "A1"),
        ("Bombero/a", "COMUNITAT VALENCIANA", None, "C1"),
        ("Cabo", "CASTILLA Y LEÓN", "Servicio de extinción de incendios", "C1"),
        ("Oficial Técnico/a", "CASTILLA Y LEÓN", "Servicio de extinción de incendios", "A1"),
        ("Inspector/a de Bombero/a", "ANDALUCÍA", None, "B"),
    ],
)
def test_por_ley(puesto, comunidad, clase, grupo):
    encontrado = grupos.por_ley(puesto, comunidad, clase)
    assert encontrado is not None and encontrado[0] == grupo and encontrado[1]


@pytest.mark.parametrize(
    ("puesto", "comunidad", "clase"),
    [
        ("Agente Cívico/a", "CATALUÑA", POLICIA),
        ("Agente Local", "CATALUÑA", POLICIA),
        ("Auxiliar de Policía Local", "GALICIA", POLICIA),
        ("Policía Local", "NAVARRA, COMUNIDAD FORAL DE", POLICIA),
        ("Policía Local", None, POLICIA),
        ("Bombero/a", "CANARIAS", None),
        # La ley andaluza ya no tiene sargentos: podían ser A2 o C1.
        ("Sargentos/as de bomberos", "ANDALUCÍA", None),
        ("Oficial/a de Jardinería", "ANDALUCÍA", "Personal de oficios"),
    ],
)
def test_sin_ley_que_lo_fije(puesto, comunidad, clase):
    assert grupos.por_ley(puesto, comunidad, clase) is None


@pytest.mark.parametrize(
    ("puesto", "grupo"),
    [("Ingeniero/a Técnico/a Industrial", "A2"), ("Arquitecto/a Técnico/a", "A2"),
     ("Trabajador/a Social", "A2"), ("Médico/a de Salud Pública", "A1"), ("Arquitecto/a", "A1"),
     ("Ingeniero/a", None), ("Técnico/a de Participación Ciudadana", None)],
)
def test_por_titulo(puesto, grupo):
    assert grupos.por_titulo(puesto) == grupo


def _plaza(puesto: str, encuadre: str) -> str:
    return f"Se convoca:\n\nUna plaza de {puesto}, {encuadre}, por el sistema de oposición.\n\nFin."


GENERAL = "perteneciente a la escala de Administración General, subescala "


@pytest.mark.parametrize(
    ("puesto", "subescala", "grupo"),
    [("Auxiliar Administrativo/a", "Administrativa y clase Auxiliar", "C2"),
     ("Auxiliar Administrativo/a", "Administrativa/Auxiliar", "C2"),
     ("Administrativo/a", "Administrativa y clase Media", "C1"),
     ("Técnico/a de Administración General", "Administrativa y clase Superior", "A1"),
     ("Técnico/a medio/a de gestión", "Técnica y clase Media", "A2")],
)
def test_clase_y_subescala_mezcladas(puesto, subescala, grupo):
    deducido = bc.grupo_por_subescala(_plaza(puesto, GENERAL + subescala))
    assert deducido is not None and deducido["grupo"] == grupo


@pytest.mark.parametrize(
    ("texto", "interna", "esperado"),
    [
        ("La tasa será de 31,10 euros; familias numerosas, 15,55 euros.", False, ["A1"]),
        ("La tasa será de 11,67 euros; familias numerosas, 5,84 euros.", True, ["A2"]),
        ("La tasa para las categorías del subgrupo C2 será de 11,66 euros.\n"
         "La tasa para las categorías del grupo E será de 9,32 euros.", False, ["C2", "SIN"]),
        ("La tasa será de 51,87 euros.", False, []),
        ("Se abonarán 31,10 euros por dieta.", False, []),
    ],
)
def test_por_tasa(texto, interna, esperado):
    assert grupos.por_tasa(texto, interna) == esperado


def _registro(titulo: str, texto: str, departamento: str = "ADMINISTRACIÓN LOCAL"):
    item = {"boe_id": "BOE-A-2026-1", "titulo": titulo, "departamento": departamento}
    return bc.registro(item, {"texto": texto}, date(2026, 12, 1))


LOCAL = "Resolución de 1 de diciembre de 2026, del Ayuntamiento de Gandia (Valencia), referente a la " \
        "convocatoria para proveer una plaza."


def test_registro_con_grupo_por_ley():
    r = _registro(LOCAL, _plaza(
        "Oficial de Policía Local", "perteneciente a la escala de Administración Especial, "
        f"subescala Servicios especiales y clase {POLICIA}"))
    assert (r["grupo_codigo"], r["raw"]["grupo_origen"]) == ("B", "ley")
    assert "Ley 17/2017" in r["grupo"]


def test_registro_laboral_no_tiene_grupo():
    r = _registro(LOCAL, _plaza("Jardinero/a", "de la plantilla de personal laboral fijo"))
    assert r["grupo_codigo"] is None and r["raw"]["laboral"] is True
    assert "convenio" in r["grupo"]
    mixta = _plaza("Jardinero/a", "de la plantilla de personal laboral fijo") + "\n\n" + _plaza(
        "Conserje", "perteneciente a la escala de Administración Especial, subescala "
        "Servicios especiales y clase Personal de oficios")
    assert "laboral" not in _registro(LOCAL, mixta)["raw"]


def test_registro_estatal_por_tasa():
    titulo = ("Resolución de 1 de diciembre de 2026, de la Subsecretaría, por la que se convoca proceso "
              "selectivo para ingreso, por el sistema general de acceso libre, en el Cuerpo de Astrónomos.")
    r = _registro(titulo, "El importe de la tasa será de 31,10 euros.", "MINISTERIO DE TRANSPORTES")
    assert (r["grupo_codigo"], r["raw"]["grupo_origen"]) == ("A1", "tasa")
