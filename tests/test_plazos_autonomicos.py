"""Lectura del plazo de solicitudes en los boletines autonómicos: DOG, BOPV y BOJA."""

from __future__ import annotations

from datetime import date

import pytest

from oposiciones.plazos import PLAZO_ESTIMADO
from oposiciones.providers import boja, bopv, doga

PUBLICADO = date(2026, 12, 11)
LECTORES = {
    "Diario Oficial de Galicia": doga._plazo,
    "Boletín Oficial del País Vasco": lambda texto, dia: bopv.plazo([texto], dia),
    "Boletín Oficial de la Junta de Andalucía": lambda texto, dia: boja.plazo([texto], dia),
}
por_boletin = pytest.mark.parametrize("boletin", LECTORES)


def leer(boletin: str, frase: str) -> list[tuple[str, str, bool]]:
    plazos, _ = LECTORES[boletin](frase.format(boletin=boletin), PUBLICADO)
    return [(p["inicio"], p["fin"], p["plazo_id"] == PLAZO_ESTIMADO) for p in plazos]


@por_boletin
@pytest.mark.parametrize(("frase", "inicio"), [
    ("se inicia el 14 de diciembre de 2026 y finaliza el 15 de enero de 2027.", "2026-12-14"),
    ("comenzará el día 14 de diciembre y finalizará a las 14.00 horas del día 15 de enero de 2027.", "2026-12-14"),
    ("será del 14 de diciembre de 2026 al 15 de enero de 2027.", "2026-12-14"),
    ("será de veinte días hábiles desde la publicación en el {boletin}, y finalizará el 15 de enero de 2027.",
     "2026-12-12"),
    ("finalizará el 15 de enero de 2027.", "2026-12-12"),
])
def test_una_fecha_escrita_vale_mas_que_contar_los_dias(boletin, frase, inicio):
    assert leer(boletin, f"El plazo de presentación de solicitudes {frase}") == [(inicio, "2027-01-15", False)]


@por_boletin
def test_sin_fecha_se_estima(boletin):
    frase = ("El plazo para presentar las solicitudes será de veinte días hábiles, contados a partir del día siguiente "
             "al de la publicación de esta convocatoria en el {boletin}.")
    assert leer(boletin, frase) == [("2026-12-12", "2027-01-13", True)]


@por_boletin
@pytest.mark.parametrize("frase", [
    "El plazo para resolver las solicitudes presentadas será de tres meses desde la publicación de esta convocatoria en el {boletin}.",
    "El plazo para presentar reclamaciones a la lista provisional de solicitudes finalizará el 15 de enero de 2027.",
    "El plazo para la presentación de los méritos será de diez días hábiles desde la publicación en el {boletin} de la lista definitiva.",
    "El plazo de presentación de solicitudes finalizará el 25 de junio de 2026.",
    "El plazo de presentación de solicitudes finalizará el 31 de febrero de 2027.",
])
def test_otros_plazos_no_son_el_de_solicitudes(boletin, frase):
    assert leer(boletin, frase) == []
