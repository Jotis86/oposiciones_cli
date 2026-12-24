"""Datos abiertos de Castilla y León: filas inventadas con la estructura de las reales, sin red."""

from __future__ import annotations

import csv
import io
from datetime import date

import httpx
import pytest

from oposiciones import web
from oposiciones.cache import Cache
from oposiciones.errors import ApiChangedError, OposicionesError
from oposiciones.http import Fetcher
from oposiciones.normalize import fuente_de
from oposiciones.providers import cyl, cyl_convenio

COLUMNAS = sorted(cyl._COLUMNAS)
LABORAL_LIBRE = (
    "Personal Funcionario y Laboral / 2024 / Personal Laboral. Ingreso Libre , "
    "Convocatorias / Procesos ordinarios / Personal Laboral. Ingreso Libre"
)
FUNCIONARIO = "Personal Funcionario y Laboral / 2025 / Cuerpos y Escalas de Funcionarios. "


def fila(**cambios: str) -> dict[str, str]:
    base = dict.fromkeys(COLUMNAS, "") | {
        "Título": "Peón (2024/2025)", "Tipo": "Convocatoria", "Clasificador": LABORAL_LIBRE,
        "Organismo gestor": "Consejería de la Presidencia, Dirección General de la Función Pública",
        "Numero de plazas": "9", "Turno libre (acceso general)": "8",
        "Turno personas con discapacidad": "1 (Si no se cubre, se acumula)",
        "Tasas": "9,05 euros (Grupo IV)", "Fecha BOCYL": "2026-12-11",
        "Fecha de inicio": "2026-12-12", "Fecha de finalización": "2027-01-13",
        "Identificador": "1285706224937",
        "Enlace al contenido": "https://empleopublico.jcyl.es/web/Convocatoria/1285706224937/Empleo",
    }
    alias = {"titulo": "Título", "clases": "Clasificador", "tipo": "Tipo", "plazas": "Numero de plazas",
             "libre": "Turno libre (acceso general)", "disc": "Turno personas con discapacidad",
             "tasas": "Tasas", "fin": "Fecha de finalización", "docs": "Nombres de documentos",
             "id": "Identificador", "url": "Enlace al contenido", "bocyl": "Fecha BOCYL"}
    return base | {alias[k]: v for k, v in cambios.items()}


def listado(*filas: dict[str, str]) -> bytes:
    salida = io.StringIO(newline="")
    escritor = csv.DictWriter(salida, COLUMNAS, delimiter=";")
    escritor.writeheader()
    escritor.writerows(filas)
    return salida.getvalue().encode("utf-8-sig")


@pytest.mark.parametrize(("cambios", "vale"), [
    ({}, True),
    ({"clases": FUNCIONARIO + "Promoción Interna"}, True),
    ({"tipo": "Bolsa de Empleo"}, False),
    ({"clases": "Empleo Temporal / Interinidades y contrataciones temporales"}, False),
    ({"clases": 'Adquisición Especialidades de "Auxiliar de Carreteras"'}, False),
])
def test_que_entra(cambios, vale):
    assert cyl.es_convocatoria(fila(**cambios)) is vale


def test_personal_laboral_sin_grupo_y_con_fechas_exactas():
    f = cyl.registro(fila())
    assert f["referencia"] == "CYL-1285706224937" and fuente_de(f["referencia"]) == "CYL"
    assert (f["titulo"], f["descripcion"]) == ("Peón", "Peón (2024/2025)")
    assert f["organismo"] == "Junta de Castilla y León, Consejería de la Presidencia"
    assert f["raw"]["laboral"] and f["grupo_codigo"] is None 
    assert "Secundaria Obligatoria" in f["titulacion"] and f["raw"]["nivel_exigido"] == "C2"
    assert f["plazas"] == {"convocadas": 9, "libres": 8, "internas": 0,
                           "discapacidad_general": 1, "discapacidad_intelectual": 0}
    assert f["plazos"][0]["fin"] == "2027-01-13" and "ESTIMAD" not in f["plazos"][0]["plazo_id"].upper()


@pytest.mark.parametrize(("tasa", "grupo"), [
    ("30,80 euros (Grupo A)", "A1"), ("25,65euros (Grupo b)", "A2"), ("15,40 (Grupo C1)", "C1"),
    ("10,35 euros (Grupo C2)", "C2"), ("", None), ("Exento", None),
])
def test_grupo_de_funcionarios_por_la_tasa(tasa, grupo):
    f = cyl.registro(fila(clases=FUNCIONARIO + "Ingreso Libre", tasas=tasa))
    assert f["grupo_codigo"] == grupo
    assert f["raw"].get("grupo_origen") == ("tasa" if grupo else None)
    assert "laboral" not in f["raw"]


def test_los_turnos_solo_si_suman():
    vacios = cyl.registro(fila(libre="", disc=""))["plazas"]
    assert vacios["convocadas"] == 9 and vacios["libres"] is None
    interna = cyl.registro(fila(clases=FUNCIONARIO + "Promoción Interna", libre="", disc=""))
    assert interna["plazas"]["internas"] == 9 and interna["plazas"]["libres"] == 0
    assert interna["via"] == "Promoción interna"


@pytest.mark.parametrize(("titulo", "grupo", "dice", "nivel", "otros"), [
    ("Técnico-a de Farmacia (2023/2024)", "III", "Farmacia y Parafarmacia", None, ""),
    ("Conductor-a Maquinista", "III", "Bachiller", "C1", "Permiso de conducir C+E"),
    ("Oficial de Montes-Conductor-a Maquinista de Autobomba", "III", "Bachiller", "C1", "Permiso de conducir C+E"),
    ("Educador/a de Centros Dependientes (Promoción Interna) (2023)", "II", "Pedagogía", "A2", ""),
    ("Encargado/a de Servicios Generales", "III", "Hostelería", "B", ""),
])
def test_titulacion_segun_el_convenio(titulo, grupo, dice, nivel, otros):
    f = cyl.registro(fila(titulo=titulo, tasas=f"9,05 euros (Grupo {grupo})"))
    assert dice in f["titulacion"] and f["requisitos"] == otros
    publica = web.ficha(f)
    assert publica["titulacion_origen"] == "convenio" and publica.get("nivel_exigido") == nivel


@pytest.mark.parametrize("cambios", [
    {"titulo": "Técnico-a de Soporte Informático", "tasas": "9,05 (Grupo III)"},  # no está en el convenio
    {"tasas": "9,05 (Grupo III)"},  # el peón es del IV: habrían cambiado la clasificación
    {"tasas": ""},
    {"clases": FUNCIONARIO + "Ingreso Libre"},
])
def test_sin_certeza_no_hay_titulacion(cambios):
    f = cyl.registro(fila(**cambios))
    assert f["titulacion"] == "" and "titulacion_origen" not in web.ficha(f)


def test_sin_nivel_solo_si_es_un_titulo_de_grado_medio():
    """La web pone «Técnico (FP)» en esos casos."""
    for _, titulacion, nivel, _ in cyl_convenio._CATEGORIAS.values():
        assert nivel or titulacion.startswith(("Título de Técnico en", "Título de FP de Grado Medio"))


def test_correccion_posterior():
    f = cyl.registro(fila(docs="Resolución (BOCyL 20-11-2026) y Corrección de errores (BOCyL 27-11-2026), Anexo"))
    assert "corrección de errores (BOCYL del 27/11/2026)" in f["observaciones"]
    assert cyl.registro(fila())["observaciones"] == ""


@pytest.mark.parametrize("cambios", [
    {"fin": ""}, {"fin": "2026-01-01"}, {"id": "x"}, {"url": "https://ejemplo.test/jcyl.es/"},
    {"url": "javascript:alert(1)"},
])
def test_sin_lo_imprescindible_no_hay_ficha(cambios):
    assert cyl.registro(fila(**cambios)) is None


def _fetcher(tmp_path, respuesta) -> Fetcher:
    return Fetcher(Cache(tmp_path), pacing=0, transport=httpx.MockTransport(lambda _: respuesta))


def test_sincronizar(tmp_path):
    cuerpo = listado(fila(), fila(id="2", fin="2026-12-20"), fila(id="3", url=""), fila(id="4", tipo="Bolsa de Empleo"))
    fichas, analisis, avisos = cyl.sincronizar(_fetcher(tmp_path, httpx.Response(200, content=cuerpo)), date(2026, 12, 24))
    assert [f["referencia"] for f in fichas] == ["CYL-1285706224937"]
    assert analisis["CYL-1285706224937"]["extraido"]["tasa"]["valor"] == 9.05
    assert avisos == ["Castilla y León: 1 convocatorias recientes sin fechas o enlace"]


def test_si_cambia_el_formato_se_dice(tmp_path):
    with pytest.raises(ApiChangedError):
        cyl.parse_listado(b"<html>Mantenimiento</html>")
    with pytest.raises(OposicionesError):
        cyl.sincronizar(_fetcher(tmp_path, httpx.Response(200, content=b"a;b\n1;2\n")), date(2026, 12, 24))
