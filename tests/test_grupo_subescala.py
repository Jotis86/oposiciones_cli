"""Grupo deducido de la subescala en los anuncios del BOE y ``--incluir-sin-grupo``."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from oposiciones import mcp
from oposiciones.cli import app
from oposiciones.db import Index
from oposiciones.niveles import AVISO_SIN_GRUPO, NIVELES
from oposiciones.normalize import today
from oposiciones.providers import boe_convocatorias as bc
from oposiciones.providers.pag import compact

INICIO = (
    "En el «Boletín Oficial de la Provincia de Zamora» número 132, de 11 de noviembre de 2026, "
    "se han publicado las bases que han de regir la convocatoria para proveer:\n\n"
)
PLAZO = (
    "\n\nEl plazo de presentación de solicitudes será de veinte días naturales a contar desde "
    "el día siguiente al de la publicación de este anuncio en el «Boletín Oficial del Estado»."
)


def _texto(*plazas: str) -> str:
    return INICIO + "\n\n".join(plazas) + PLAZO


AUXILIAR = (
    "Una plaza de Auxiliar Administrativo/a, perteneciente a la escala de Administración "
    "General, subescala Auxiliar, por el sistema de concurso-oposición, en turno libre."
)
INGENIERO = (
    "Una plaza de Ingeniero/a, perteneciente a la escala de Administración Especial, "
    "subescala Técnica y clase Superior, por el sistema de oposición, en turno libre."
)
ARQUITECTO_TECNICO = (
    "Una plaza de Arquitecto/a Técnico/a, perteneciente a la escala de Administración "
    "Especial, subescala Técnica, clase Media, por el sistema de concurso-oposición."
)
OFICIOS = (
    "Dos plazas de Oficial de Mantenimiento, pertenecientes a la escala de Administración "
    "Especial, subescala Servicios Especiales, clase Personal de Oficios, por oposición."
)
OPERARIO = "Una plaza de Operario/a de Limpieza, personal laboral fijo, por concurso-oposición."


# --- deducción ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("plaza", "grupo"),
    [
        (AUXILIAR, "C2"),
        (INGENIERO, "A1"),
        (ARQUITECTO_TECNICO, "A2"),
        ("Una plaza de Administrativo/a, perteneciente a la escala de Administración General, "
         "subescala Administrativa, por el sistema de oposición.", "C1"),
        ("Una plaza de Técnico/a de Gestión, perteneciente a la escala de Administración "
         "General, subescala Gestión y clase Media, mediante concurso-oposición.", "A2"),
        ("Una plaza de TAG, perteneciente a la escala de Administración General, subescala "
         "Técnica, por el sistema de oposición.", "A1"),
        ("Una plaza de Ordenanza, perteneciente a la escala de Administración General, "
         "subescala Subalterna, por el sistema de concurso.", "SIN"),
    ],
)
def test_grupo_por_subescala(plaza, grupo):
    deducido = bc.grupo_por_subescala(_texto(plaza))
    assert deducido is not None
    assert deducido["grupo"] == grupo and deducido["grupos"] == [grupo]
    assert deducido["evidencia"].startswith("pertenecient")


@pytest.mark.parametrize(
    "plaza",
    [
        OFICIOS,
        OPERARIO,
        # La clase contradice la subescala y el puesto no lo aclara.
        "Dos plazas de Administrativo/a, pertenecientes a la escala de Administración "
        "General, subescala Administrativa y clase Auxiliar, por el sistema de oposición.",
        # El título (A2) contradice la clase (A1), o la clase (A2) contradice la subescala (A1).
        "Una plaza de Arquitecto/a Técnico/a, perteneciente a la escala de Administración "
        "Especial, subescala Técnica y clase Superior, por el sistema de oposición.",
        "Una plaza de Técnico/a de Administración General, perteneciente a la escala de "
        "Administración General, subescala Técnica y clase Media, por el sistema de oposición.",
        # Técnica sin clase, o clase Auxiliar (puede ser B o C1): no se deduce.
        "Una plaza de Técnico/a, perteneciente a la escala de Administración Especial, "
        "subescala Técnica, por el sistema de oposición.",
        "Una plaza de Delineante, perteneciente a la escala de Administración Especial, "
        "subescala Técnica y clase Auxiliar, por el sistema de oposición.",
        # Escala de origen en la promoción interna, no la de la plaza.
        "Una plaza de Administrativo/a por promoción interna. Podrán participar los "
        "funcionarios de la escala de Administración General, subescala Auxiliar.",
    ],
)
def test_no_se_deduce_sin_regla_fija(plaza):
    assert bc.grupo_por_subescala(_texto(plaza)) is None


def test_varias_plazas_de_grupos_distintos():
    deducido = bc.grupo_por_subescala(_texto(INGENIERO, ARQUITECTO_TECNICO))
    assert deducido is not None
    assert deducido["grupo"] is None and deducido["grupos"] == ["A1", "A2"]


@pytest.mark.parametrize("otra", [OFICIOS, OPERARIO])
def test_plazas_mezcladas_dan_un_grupo_incompleto(otra):
    # Una plaza de grupo desconocido (oficios, laboral) no se lleva el grupo de las
    # demás, ni las demás pierden el suyo.
    deducido = bc.grupo_por_subescala(_texto(AUXILIAR, otra))
    assert deducido is not None
    assert deducido["grupo"] is None
    assert deducido["grupos"] == ["C2"] and deducido["incompleto"] is True


def test_registro_con_plazas_mezcladas():
    r = _registro("BOE-A-2026-5", INGENIERO, OPERARIO)
    assert r["grupo_codigo"] is None
    assert r["raw"]["grupos"] == ["A1"] and r["raw"]["grupo_incompleto"] is True
    assert "otras plazas sin grupo conocido" in r["grupo"]
    ficha = compact(r)
    assert ficha["grupos"] == ["A1"] and ficha["grupo_incompleto"] is True


def test_texto_sin_parrafos_de_plazas():
    texto = ("Se convoca una plaza de Arquitecto, perteneciente a la escala de Administración "
             "Especial, subescala Técnica y clase Superior, por oposición.")
    deducido = bc.grupo_por_subescala(texto)
    assert deducido is not None and deducido["grupo"] == "A1"


def _item(boe_id: str) -> dict[str, Any]:
    return {
        "boe_id": boe_id,
        "titulo": "Resolución de 20 de noviembre de 2026, del Ayuntamiento de Cubillos "
                  "(Zamora), referente a la convocatoria para proveer varias plazas.",
        "departamento": "ADMINISTRACIÓN LOCAL",
        "epigrafe": "Personal funcionario y laboral",
    }


def _registro(boe_id: str, *plazas: str, publicado: date | None = None) -> dict[str, Any]:
    # Publicado hace unos días: el plazo ya está abierto (empieza el día siguiente).
    publicado = publicado or today() - timedelta(days=3)
    return bc.registro(_item(boe_id), {"texto": _texto(*plazas)}, publicado)


def test_registro_guarda_el_plazo():
    assert _registro("BOE-A-2026-6", AUXILIAR)["raw"]["plazo"] == {"dias": 20, "tipo": "naturales"}
    texto = _texto(AUXILIAR).replace("veinte días naturales", "un mes")
    r = bc.registro(_item("BOE-A-2026-7"), {"texto": texto}, date(2026, 11, 30))
    assert r["raw"]["plazo"] == {"meses": 1}
    # 30 de noviembre + 1 mes = 30 de diciembre (miércoles, hábil).
    assert r["plazos"][0]["fin"] == "2026-12-30"
    assert "1 mes, de fecha a fecha" in r["plazos"][0]["mas_informacion"]


def test_universidad_estatal_es_nacional():
    item = {"boe_id": "BOE-A-2026-8", "departamento": "UNIVERSIDADES",
            "titulo": "Resolución de 20 de noviembre de 2026, de la Universidad Nacional de "
                      "Educación a Distancia, por la que se convocan pruebas selectivas."}
    assert bc.registro(item, {"texto": ""}, date(2026, 12, 1))["ambito"] == "NACIONAL"
    item["titulo"] = item["titulo"].replace("Nacional de Educación a Distancia", "de Granada")
    granada = bc.registro(item, {"texto": ""}, date(2026, 12, 1))
    assert granada["ambito"] == "AUTONÓMICO"
    assert granada["comunidad"] == "ANDALUCÍA" and granada["provincia"] == ""
    item["titulo"] = item["titulo"].replace("de Granada", "Rey Juan Carlos")
    assert bc.registro(item, {"texto": ""}, date(2026, 12, 1))["comunidad"] == "MADRID, COMUNIDAD DE"


def test_registro_con_grupo_deducido():
    r = _registro("BOE-A-2026-1", AUXILIAR)
    assert r["grupo_codigo"] == "C2"
    assert r["grupo"].startswith("Deducido de la subescala (C2): perteneciente")
    assert r["raw"]["grupo_origen"] == "subescala" and r["raw"]["grupos"] == ["C2"]
    assert compact(r)["grupo_origen"] == "subescala"
    assert "grupos" not in compact(r)


def test_registro_con_varios_grupos():
    r = _registro("BOE-A-2026-2", INGENIERO, ARQUITECTO_TECNICO)
    assert r["grupo_codigo"] is None
    assert compact(r)["grupos"] == ["A1", "A2"]


def test_registro_sin_grupo():
    r = _registro("BOE-A-2026-3", OFICIOS)
    assert r["grupo_codigo"] is None and "grupo_origen" not in r["raw"]
    assert compact(r)["grupo_origen"] is None


def test_registro_con_grupo_en_el_anuncio():
    r = _registro("BOE-A-2026-4", "Una plaza de Conserje, encuadrada en el subgrupo C2, por "
                                  "el sistema de concurso-oposición.")
    assert r["grupo_codigo"] == "C2" and r["raw"]["grupo_origen"] == "anuncio"


# --- filtros --------------------------------------------------------------------------------


@pytest.fixture
def index_boe(built_index: Index, records_today: list[dict[str, Any]]) -> Index:
    built_index.rebuild(
        [
            *records_today,
            _registro("BOE-A-2026-10", AUXILIAR),
            _registro("BOE-A-2026-11", INGENIERO, ARQUITECTO_TECNICO),
            _registro("BOE-A-2026-12", OFICIOS),
            _registro("BOE-A-2026-13", INGENIERO, OPERARIO),
        ],
        {"name": "test"},
    )
    return built_index


def _boe(refs: list[str]) -> set[str]:
    return {r for r in refs if r.startswith("BOE-")}


def _buscar(index: Index, **filtros: Any) -> set[str]:
    records, _ = index.search(limit=100, **filtros)
    return _boe([r["referencia"] for r in records])


def test_buscar_por_grupo(index_boe):
    assert _buscar(index_boe, grupo="C2") == {"BOE-A-2026-10"}
    assert _buscar(index_boe, grupo="A2") == {"BOE-A-2026-11"}  # una de sus plazas
    assert _buscar(index_boe, grupo="C1") == set()
    assert _buscar(index_boe, grupo="A1") == {"BOE-A-2026-11", "BOE-A-2026-13"}
    # La 13 tiene una plaza laboral sin grupo: entra también por --incluir-sin-grupo.
    assert _buscar(index_boe, grupo="C1", sin_grupo=True) == {"BOE-A-2026-12", "BOE-A-2026-13"}
    # Las de varios grupos conocidos no entran por --incluir-sin-grupo.
    assert _buscar(index_boe, grupo="C2", sin_grupo=True) == {
        "BOE-A-2026-10", "BOE-A-2026-12", "BOE-A-2026-13"
    }


def test_buscar_por_nivel(index_boe):
    assert _buscar(index_boe, mi_nivel=NIVELES["eso"]) == {"BOE-A-2026-10"}
    assert _buscar(index_boe, mi_nivel=NIVELES["diplomatura"]) == {
        "BOE-A-2026-10", "BOE-A-2026-11"
    }
    assert _buscar(index_boe, mi_nivel=NIVELES["eso"], sin_grupo=True) == {
        "BOE-A-2026-10", "BOE-A-2026-12", "BOE-A-2026-13"
    }


def test_plazos_y_calendario_por_grupo(index_boe):
    plazos = index_boe.plazos(dias=60, grupo="C1", sin_grupo=True)
    assert _boe([r["referencia"] for r in plazos]) == {"BOE-A-2026-12", "BOE-A-2026-13"}
    calendario = index_boe.calendar(dias=60, mi_nivel=NIVELES["grado"])
    assert _boe([r["referencia"] for r in calendario]) == {
        "BOE-A-2026-10", "BOE-A-2026-11", "BOE-A-2026-13"
    }


def test_ficha_dice_de_donde_sale_el_grupo(index_boe):
    assert index_boe.get("BOE-A-2026-10")["grupo_origen"] == "subescala"
    assert "grupos" not in index_boe.get("BOE-A-2026-10")
    assert index_boe.get("BOE-A-2026-11")["grupos"] == ["A1", "A2"]
    mezclada = index_boe.get("BOE-A-2026-13")
    assert mezclada["grupos"] == ["A1"] and mezclada["grupo_incompleto"] is True
    assert index_boe.get("BOE-A-2026-12")["grupo_origen"] is None
    pag = next(r for r in index_boe.search(limit=100)[0] if not r["referencia"].startswith("BOE"))
    assert pag["grupo_origen"] == ("PAG" if pag.get("grupo_codigo") else None)


def _cli(index: Index, tmp_path: Path, *args: str):
    return CliRunner().invoke(
        app,
        ["--cache-dir", str(index.path.parent), "--data-dir", str(tmp_path / "data"),
         "--offline", *args],
    )


@pytest.mark.parametrize(
    "orden",
    [
        ["buscar", "--grupo", "C1", "--incluir-sin-grupo"],
        ["nuevas", "--grupo", "C1", "--incluir-sin-grupo"],
        ["abiertas", "--grupo", "C1", "--incluir-sin-grupo", "--en", "60"],
        ["abiertas", "--calendario", "--grupo", "C1", "--incluir-sin-grupo"],
    ],
)
def test_cli_incluir_sin_grupo(index_boe, tmp_path, orden):
    result = _cli(index_boe, tmp_path, *orden)
    assert result.exit_code == 0, result.output
    assert "BOE-A-2026-12" in result.stdout
    assert "incluir-sin-grupo" in result.stderr


def test_cli_sin_la_opcion_no_salen(index_boe, tmp_path):
    result = _cli(index_boe, tmp_path, "buscar", "--grupo", "C1")
    assert result.exit_code == 0, result.output
    assert "BOE-A-2026-12" not in result.stdout
    assert json.loads(result.stdout)["filtros"]["incluir_sin_grupo"] is False


def test_cli_sin_filtro_de_grupo_no_avisa(index_boe, tmp_path):
    result = _cli(index_boe, tmp_path, "buscar", "--incluir-sin-grupo")
    assert result.exit_code == 0, result.output
    assert "incluir-sin-grupo" not in result.stderr


def test_mcp_incluir_sin_grupo(index_boe, tmp_path):
    from oposiciones.cache import Cache
    from oposiciones.runtime import State

    mcp._STATE = State(cache=Cache(index_boe.path.parent), data_dir=tmp_path / "data",
                       offline=True)
    try:
        buscar = mcp._buscar(None, "C1", None, None, None, False, 100, None, None, False, True)
        assert "BOE-A-2026-12" in {c["referencia"] for c in buscar["convocatorias"]}
        plazos = mcp._plazos(60, 100, "eso", None, True)
        assert "BOE-A-2026-12" in {p["referencia"] for p in plazos["plazos"]}
        assert AVISO_SIN_GRUPO in mcp._state().warnings
    finally:
        mcp._STATE = None
