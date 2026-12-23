"""Dónde están las bases: textos con las fórmulas del BOE, sin red."""

from __future__ import annotations

import pytest

from oposiciones.providers import pdf
from oposiciones.providers.boletines import DIRECTORIO, enlace, enlace_fecha, extraer_bases

LUGO = "«Boletín Oficial de la Provincia de Lugo»"


def test_bases_con_numero_y_fecha():
    texto = (
        f"En el {LUGO} número 95, de 22 de mayo de 2026, se han publicado las bases que han de "
        "regir la convocatoria para proveer: Una plaza de Conserje. El plazo será de veinte días "
        "desde la publicación en el «Boletín Oficial del Estado»."
    )
    assert extraer_bases(texto) == {
        "boletin": "Boletín Oficial de la Provincia de Lugo", "numero": "95",
        "fecha": "2026-05-22", "url": enlace(LUGO), "url_fecha": None, "tambien_en": [],
        "rectificaciones": [],
    }
    assert pdf.analyze_text(texto)["extraido"]["bases"]["numero"] == "95"


def test_sin_numero_o_con_siglas():
    barcelona = extraer_bases(
        "En el «Boletín Oficial de la Provincia de Barcelona», de 16 de noviembre de 2026, se han "
        "publicado íntegramente las bases que han de regir la convocatoria."
    )
    assert (barcelona["numero"], barcelona["fecha"]) == (None, "2026-11-16")
    assert barcelona["url_fecha"] == "https://bop.diba.cat/anteriors/2026-11-16"
    canarias = extraer_bases(
        "En el «Boletín Oficial de Canarias» (BOC), número 233, de fecha 19 de noviembre de 2026, "
        "se publicaron las bases de la convocatoria."
    )
    assert (canarias["numero"], canarias["fecha"]) == ("233", "2026-11-19")


def test_rectificadas():
    r = extraer_bases(
        f"En el {LUGO} número 78, de 30 de junio de 2026, se han publicado las bases. Dichas bases "
        f"fueron rectificadas en los términos publicados en el {LUGO} número 115, de 26 de "
        "septiembre de 2026."
    )
    assert r["numero"] == "78"
    assert [x["numero"] for x in r["rectificaciones"]] == ["115"]


def test_plazo_reabierto_por_rectificacion():
    """Las bases son las que recuerda la primera frase, no el anuncio de rectificación."""
    r = extraer_bases(
        "En el «Boletín Oficial del Estado» número 1, de 2 de enero de 2026, se ha publicado la "
        "Resolución del Ayuntamiento, referente a la convocatoria para proveer una plaza, según "
        f"las bases publicadas en el {LUGO} número 154, de 11 de agosto de 2026. En el {LUGO} "
        "número 209, de 28 de octubre de 2026, y en el «Boletín Oficial de la Junta de "
        "Andalucía» número 222, de 17 de noviembre de 2026, se ha publicado anuncio de "
        "rectificación de dichas bases."
    )
    assert r["numero"] == "154"
    assert [x["numero"] for x in r["rectificaciones"]] == ["209", "222"]


@pytest.mark.parametrize("texto", [
    "Las bases figuran en el anexo.",
    "En el «Boletín Oficial del Estado» número 3, de 4 de enero de 2026, se han publicado las bases.",
    f"En el {LUGO} número 9, de 1 de mayo de 2026, se han publicado las bases. " + "Tema. " * 1200,
])
def test_no_inventa(texto):
    assert extraer_bases(texto) is None


def test_fecha_imposible_y_boletin_desconocido():
    r = extraer_bases(
        "En el «Boletín Oficial de la Provincia de Cuenca» número 5, de 31 de febrero de 2026, se "
        "han publicado las bases."
    )
    assert r["fecha"] is None
    assert r["url"] == DIRECTORIO
    assert enlace("Boletín Oficial de la Provincia de Jaén") == enlace(
        "Boletín Oficial de la Provincia de Jaen"
    )


def test_enlace_por_fecha():
    granada = "Boletín Oficial de la Provincia de Granada"
    assert enlace_fecha(granada, "2026-10-06").endswith("/BOP-06-10-2026/")
    assert enlace_fecha("Boletín Oficial de la Comunidad de Madrid", "2026-11-18") == (
        "https://www.bocm.es/search-day-month?field_date%5Bdate%5D=18%2F11%2F2026"
    )
    assert enlace_fecha(granada, None) is None
    assert enlace_fecha("Boletín Oficial de la Provincia de Lugo", "2026-10-06") is None
