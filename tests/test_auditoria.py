"""El script de auditoría (scripts/auditar.py) y su fichero de casos, sin red."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
CASOS = RAIZ / "tests" / "auditoria" / "casos.json"


@pytest.fixture(scope="module")
def auditar():
    spec = importlib.util.spec_from_file_location("auditar", RAIZ / "scripts" / "auditar.py")
    assert spec and spec.loader
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="module")
def casos():
    return json.loads(CASOS.read_text(encoding="utf-8"))


def test_casos_bien_formados(casos):
    assert len(casos["casos"]) >= 80
    referencias = [c["referencia"] for c in casos["casos"]]
    assert len(referencias) == len(set(referencias))
    for caso in casos["casos"]:
        assert caso["boe_id"].startswith("BOE-")
        assert caso["muestra"] in {"ajuste", "control", "temario"}
        assert caso["verificado"], caso["referencia"]
        assert set(caso["ficha"]) >= {"titulo", "grupo_codigo", "plazas", "plazo_info"}
    for conocido in casos["conocidos"]:
        assert conocido["referencia"] in referencias and conocido["motivo"]


def test_casos_no_incluyen_textos_de_terceros(casos):
    # AGENTS.md: no se redistribuyen datos completos de terceros; los textos se descargan.
    for caso in casos["casos"]:
        assert "texto" not in caso and "texto" not in caso["ficha"]
        assert len(json.dumps(caso, ensure_ascii=False)) < 3000


def test_registro_tiene_la_forma_de_una_ficha(auditar, casos):
    caso = casos["casos"][0]
    registro = auditar.registro(caso)
    assert registro["referencia"] == caso["referencia"]
    assert registro["plazos"] == [{"mas_informacion": caso["ficha"]["plazo_info"]}]


def test_comparar_estados(auditar):
    caso = {
        "verificado": {"plazas": 3, "grupo": "C1", "temario": 50, "sin_ficha_plazas": 3,
                       "sin_ficha_grupo": "A1"},
        "regresion": {"tasa": 15.5, "temario_extra": 10},
    }
    valores = {"plazas": 3, "grupo": "B", "temario": 49, "sin_ficha_plazas": None,
               "sin_ficha_grupo": "A2", "tasa": 15.5, "temario_extra": 11}
    estados = {campo: estado for campo, estado, _, _ in auditar.comparar(caso, valores)}
    assert estados == {
        "plazas": "ok",
        "grupo": "ok",               # B explícito frente a C1 del PAG
        "temario": "error",
        "sin_ficha_plazas": "null",  # sin ficha, no inventar es aceptable
        "sin_ficha_grupo": "error",
        "tasa": "igual",
        "temario_extra": "cambia",
    }


def test_null_con_ficha_es_error(auditar):
    filas = auditar.comparar({"verificado": {"plazas": 3}, "regresion": {}}, {"plazas": None})
    assert filas == [("plazas", "error", 3, None)]


def test_analizar_un_caso_sin_red(auditar):
    caso = {
        "referencia": "1", "boe_id": "BOE-A-2026-1",
        "ficha": {"titulo": "Administrativo", "grupo_codigo": "C1",
                  "plazas": {"convocadas": 2, "libres": 2, "internas": 0},
                  "plazo_info": "Veinte días hábiles."},
        "verificado": {"plazas": 2, "sin_ficha_plazas": 2},
        "regresion": {},
    }
    texto = "Se convocan dos plazas de Administrativo, subgrupo C1. La tasa será de 12 euros."
    valores = auditar.analizar(texto, caso)
    assert valores["plazas"] == 2 and valores["sin_ficha_plazas"] == 2
    assert valores["grupo"] == "C1" and valores["tasa"] == 12.0
    assert valores["plazo"] == {"dias": 20, "tipo": "hábiles"}


# --- fichas del BOE --------------------------------------------------------------------------

CASOS_BOE = RAIZ / "tests" / "auditoria" / "boe_fichas.json"


@pytest.fixture(scope="module")
def casos_boe():
    return json.loads(CASOS_BOE.read_text(encoding="utf-8"))


def test_casos_boe_bien_formados(casos_boe, auditar):
    casos = casos_boe["casos"]
    assert len(casos) >= 40
    ids = [c["boe_id"] for c in casos]
    assert len(ids) == len(set(ids))
    assert {c["muestra"] for c in casos} == {"ajuste", "control", "revision"}
    for caso in casos:
        assert caso["boe_id"].startswith("BOE-A-")
        campos = set(caso["verificado"])
        assert campos and campos <= set(auditar.CAMPOS_BOE), caso["boe_id"]
        # ``turnos`` se añadió después; los casos ``parcial`` solo traen lo que se leyó.
        assert caso.get("parcial") or set(auditar.CAMPOS_BOE) - campos <= {"turnos"}, caso["boe_id"]
    for conocido in casos_boe["conocidos"]:
        assert conocido["boe_id"] in ids and conocido["motivo"]


def test_casos_boe_no_incluyen_textos(casos_boe):
    for caso in casos_boe["casos"]:
        assert "texto" not in caso and "titulo" not in caso
        assert len(json.dumps(caso, ensure_ascii=False)) < 1000


def test_comparar_boe_estados(auditar):
    caso = {"verificado": {"plazas": 3, "grupo": None, "grupos": ["A1"], "provincia": "MADRID",
                           "organismo": "Ayuntamiento de X"}}
    valores = {"plazas": None, "grupo": "C1", "grupos": [], "provincia": "MADRID",
               "organismo": "Ayuntamiento de Y"}
    estados = {campo: estado for campo, estado, _, _ in auditar.comparar_boe(caso, valores)}
    assert estados == {
        "plazas": "null",      # no se extrajo: no inventa
        "grupo": "error",      # un grupo donde no lo hay: inventado
        "grupos": "null",
        "provincia": "ok",
        "organismo": "error",
    }


def test_ficha_boe_sin_red(auditar):
    documento = {
        "boe_id": "BOE-A-2026-1",
        "fecha_publicacion": "2026-12-01",
        "organismo": "Administración Local",
        "titulo": "Resolución de 20 de noviembre de 2026, del Ayuntamiento de Utebo "
                  "(Zaragoza), referente a la convocatoria para proveer una plaza.",
        "texto": "Se han publicado las bases que han de regir la convocatoria para proveer:\n\n"
                 "Una plaza de Administrativo/a, perteneciente a la escala de Administración "
                 "General, subescala Administrativa, por el sistema de oposición.\n\n"
                 "El plazo de presentación de solicitudes será de veinte días hábiles a contar "
                 "desde el siguiente al de la publicación de esta resolución.",
    }
    assert auditar.ficha_boe(documento) == {
        "organismo": "Ayuntamiento de Utebo",
        "ambito": "LOCAL",
        "provincia": "ZARAGOZA",
        "comunidad": "ARAGÓN",
        "plazas": 1,
        "grupo": "C1",
        "grupos": ["C1"],
        "grupo_incompleto": False,
        "plazo": {"dias": 20, "tipo": "hábiles"},
        "plazo_desde": "BOE",
        "turnos": None,
    }
