"""--mi-nivel y --turno: resolución de valores, regla de doctorado, índice, CLI y MCP."""

from __future__ import annotations

import copy
import json
from datetime import timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from oposiciones import mcp
from oposiciones.cache import Cache
from oposiciones.cli import app
from oposiciones.db import Index, refresh_states
from oposiciones.errors import UsageError
from oposiciones.niveles import (
    AVISO_NIVEL,
    NIVELES,
    clausulas,
    exige_doctorado,
    nivel_exigido,
    para_web,
    resolver_nivel,
    resolver_turno,
    titulacion_generica,
)
from oposiciones.normalize import today
from oposiciones.providers.pag import compact
from oposiciones.runtime import State

# --- resolución de valores -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("valor", "nombre"),
    [
        ("grado", "grado"),
        ("Grado", "grado"),
        ("Máster", "master"),
        ("doctor", "doctorado"),
        ("Licenciado", "licenciatura"),
        ("ingeniero técnico", "diplomatura"),
        ("Diplomado", "diplomatura"),
        ("FP superior", "tecnico-superior"),
        ("tecnico-superior", "tecnico-superior"),
        ("técnico superior", "tecnico-superior"),
        ("Bachiller", "bachillerato"),
        ("grado medio", "tecnico"),
        ("ESO", "eso"),
        ("ninguna", "sin-titulacion"),
        ("sin titulación", "sin-titulacion"),
    ],
)
def test_resolver_nivel(valor, nombre):
    assert resolver_nivel(valor).nombre == nombre


def test_resolver_nivel_vacio_e_invalido():
    assert resolver_nivel(None) is None
    assert resolver_nivel("") is None
    with pytest.raises(UsageError, match="grado"):
        resolver_nivel("carnet de conducir")


def test_un_titulo_superior_incluye_los_grupos_inferiores():
    orden = ["doctorado", "grado", "diplomatura", "tecnico-superior", "eso", "sin-titulacion"]
    for superior, inferior in zip(orden, orden[1:], strict=False):
        assert set(NIVELES[inferior].grupos) <= set(NIVELES[superior].grupos)
    assert "A1" not in NIVELES["diplomatura"].grupos
    assert NIVELES["eso"].grupos == ("C2", "SIN")


@pytest.mark.parametrize(
    ("valor", "turno"),
    [
        ("libre", "libre"),
        ("Libres", "libre"),
        ("promoción interna", "interna"),
        ("promocion-interna", "interna"),
        ("interna", "interna"),
        ("discapacidad", "discapacidad"),
    ],
)
def test_resolver_turno(valor, turno):
    assert resolver_turno(valor) == turno


def test_resolver_turno_invalido():
    assert resolver_turno(None) is None
    with pytest.raises(UsageError, match="libre"):
        resolver_turno("nocturno")


# --- regla de doctorado (textos reales del PAG) ------------------------------------------------


@pytest.mark.parametrize(
    "titulacion",
    [
        "Doctor",
        "Doctor/a",
        "Doctora o Doctor",
        "Doctorado.",
        "Doctor. Obtención del título con una antelación máxima de 4 años con respecto a la "
        "publicación de la convocatoria; se entenderá como fecha de obtención del grado de "
        "doctor la fecha de lectura y aprobación de la tesis doctoral.",
        "Doctor. Licenciatura/ Grado en Física.",
        "Doctor/a. Titulación 2: Licenciatura en Ciencias Físicas, o Grado en Física.",
        "Doctor en Medicina y Cirugía",
        "Titulación académica oficial de doctor en el ámbito de la economía",
        "Estar en posesión de la titulación universitaria oficial de doctorado en Psicología",
        "Diplomado/a Universitario/a o Graduado/a en Enfermería. Estar en posesión del título "
        "de doctor",
        "Grado en Biología, máster y doctorado en alguna de las disciplinas de la Salud",
    ],
)
def test_exige_doctorado(titulacion):
    assert exige_doctorado(titulacion) is True


@pytest.mark.parametrize(
    "titulacion",
    [
        None,
        "",
        "Graduado en Educación Secundaria Obligatoria o equivalente",
        "Doctor, Licenciado, Ingeniero, Arquitecto o Grado",
        "Doctor/a, Licenciado/a, Ingeniero/a, Arquitecto/a o Graduado/a",
        "doctor o doctora, licenciado o licenciada, ingeniero o ingeniera, arquitecto o "
        "arquitecta, o el título de grado correspondiente",
        "Licenciado o Doctor en Medicina y Cirugía",
        "Grado, licenciatura o doctorado en Periodismo",
        "Estar en posesión de los estudios previos que habiliten para acceder a un programa "
        "de doctorado",
    ],
)
def test_no_exige_doctorado(titulacion):
    assert exige_doctorado(titulacion) is False


def test_clausulas_con_prefijo():
    clauses, params = clausulas(NIVELES["eso"], "discapacidad", prefix="c.")
    assert clauses[0].startswith("(c.grupo_codigo IN (?, ?) OR")
    assert "json_each(c.raw_json, '$.grupos')" in clauses[0]
    assert params == ["C2", "SIN", "C2", "SIN"]
    assert "NOT exige_doctorado(c.titulacion)" in clauses
    assert "c.plazas_discapacidad_general" in clauses[-1]
    assert clausulas(None, None) == ([], [])
    clauses, _ = clausulas(NIVELES["doctorado"], None)
    assert not any("exige_doctorado" in clause for clause in clauses)


# --- índice ----------------------------------------------------------------------------------

HOY = today()


def _plazas(libres=0, internas=0, general=0, intelectual=0):
    return {
        "convocadas": libres + internas + general + intelectual,
        "libres": libres,
        "internas": internas,
        "discapacidad_general": general,
        "discapacidad_intelectual": intelectual,
    }


CASOS = {
    # referencia: (grupo, titulación, plazas)
    "doctor": ("A1", "Doctor.", _plazas(libres=1)),
    "a1": ("A1", "Doctor, Licenciado, Ingeniero, Arquitecto o Grado", _plazas(2, 1)),
    "a2": ("A2", "Diplomatura o Grado", _plazas(internas=3)),
    "c1": ("C1", "Bachiller o Técnico", _plazas(general=1)),
    "b": ("B", "Técnico Superior", _plazas(intelectual=1)),
    "c2": ("C2", "Graduado en ESO", _plazas(libres=1)),
    "sin": ("SIN", "Certificado de escolaridad", _plazas(intelectual=2)),
    "desconocido": (None, "Ver en la convocatoria", _plazas(libres=1)),
}


@pytest.fixture
def index(tmp_path: Path, sample_records) -> Index:
    records = []
    for ref, (grupo, titulacion, plazas) in CASOS.items():
        record = copy.deepcopy(sample_records[0])
        record.update(
            referencia=ref,
            boe_id=None,
            tipo="CONVOCATORIA",
            grupo_codigo=grupo,
            titulacion=titulacion,
            plazas=plazas,
            fecha_publicacion=HOY.isoformat(),
            plazos=[
                {
                    "plazo_id": f"{ref}-1",
                    "inicio": (HOY - timedelta(days=1)).isoformat(),
                    "fin": (HOY + timedelta(days=10)).isoformat(),
                }
            ],
        )
        refresh_states(record, HOY)
        records.append(record)
    built = Index(tmp_path / "index.db")
    built.rebuild(records, {"name": "test", "cached": False})
    return built


def _refs(index: Index, **filters) -> set[str]:
    found, _ = index.search(limit=50, **filters)
    return {record["referencia"] for record in found}


@pytest.mark.parametrize(
    ("nivel", "esperadas"),
    [
        ("doctorado", {"doctor", "a1", "a2", "b", "c1", "c2", "sin"}),
        ("grado", {"a1", "a2", "b", "c1", "c2", "sin"}),
        ("diplomatura", {"a2", "b", "c1", "c2", "sin"}),
        ("tecnico-superior", {"b", "c1", "c2", "sin"}),
        ("bachillerato", {"c1", "c2", "sin"}),
        ("eso", {"c2", "sin"}),
        ("sin-titulacion", {"sin"}),
    ],
)
def test_search_mi_nivel(index, nivel, esperadas):
    assert _refs(index, mi_nivel=resolver_nivel(nivel)) == esperadas


@pytest.mark.parametrize(
    ("turno", "esperadas"),
    [
        ("libre", {"doctor", "a1", "c2", "desconocido"}),
        ("interna", {"a1", "a2"}),
        ("discapacidad", {"b", "c1", "sin"}),
    ],
)
def test_search_turno(index, turno, esperadas):
    assert _refs(index, turno=turno) == esperadas


def test_search_combina_nivel_turno_y_grupo(index):
    assert _refs(index, mi_nivel=resolver_nivel("grado"), turno="interna") == {"a1", "a2"}
    assert _refs(index, mi_nivel=resolver_nivel("grado"), turno="interna", grupo="A2") == {"a2"}


def test_grupo_b_del_boe_no_se_pierde(index):
    assert _refs(index, grupo="B") == {"b", "c1"}
    assert _refs(index, grupo="C1") == {"c1"}
    assert {r["referencia"] for r in index.plazos(dias=30, grupo="B")} == {"b", "c1"}
    assert {r["referencia"] for r in index.calendar(dias=30, grupo="B")} == {"b", "c1"}


@pytest.mark.parametrize(
    ("titulacion", "generica"),
    [
        ("el título de Licenciado, Ingeniero, Arquitecto o Grado.", True),
        ("el título de Diplomado Universitario, Ingeniero Técnico, Arquitecto Técnico o Grado a "
         "la fecha de fin del plazo de presentación de solicitudes.", True),
        ("título universitario de grado o bien licenciatura, ingeniería superior o "
         "arquitectura, o titulación equivalente, o cumplir las condiciones", True),
        ("título universitario de Grado, Diplomatura Universitaria, Ingeniero Técnico, Arquitecto "
         "Técnico o título declarado equivalente, o del resguardo de haber satisfecho", True),
        ("el título de Licenciatura o Grado en Medicina a la fecha de fin del plazo", False),
        ("el título de Ingeniero Técnico de Obras Públicas", False),
        ("Título de ingeniería o grado más máster que habilite para la profesión", False),
        ("título de Graduado en Educación Secundaria Obligatoria", False),
        ("título de Grado", True),
        ("Ver en la convocatoria", False),
        (None, False),
    ],
)
def test_titulacion_generica(titulacion, generica):
    assert titulacion_generica(titulacion) is generica


@pytest.mark.parametrize(
    ("titulacion", "nivel"),
    [
        ("el título de Graduado en Educación Secundaria Obligatoria.", "C2"),
        ("título de Técnico, Graduado en Educación Secundaria, o titulación equivalente", "C2"),
        ("título de Graduado en Educación Secundaria Obligatoria, Bachiller Elemental", "C2"),
        ("el título de Bachiller o Técnico", "C1"),
        ("Título de Formación Profesional de grado superior en Informática", "B"),
        ("título universitario de Grado, Diplomatura Universitaria, Ingeniero Técnico", "A2"),
        ("título de Licenciatura, Ingeniería, Arquitectura, Grado o equivalentes", "A1"),
        ("Título universitario oficial de Licenciado/a, Graduado/a en Informática", "A1"),
        ("el título que a continuación se indica", None),
        ("Bachiller", None),
        ("título de Grado y máster habilitante", None),
        ("", None),
    ],
)
def test_nivel_exigido(titulacion, nivel):
    assert nivel_exigido(titulacion) == nivel


def test_reglas_de_estudios_para_la_web():
    reglas = para_web()
    assert set(reglas) == set(NIVELES)
    assert reglas["grado"]["por_confirmar"] == {
        "A1": "carrera_concreta", "A2": "carrera_concreta", "B": "tecnico_superior",
    }
    assert reglas["bachillerato"]["por_confirmar"] == {}
    assert reglas["eso"]["interna_sin_titulo"] == ["C1"]
    # La copia que usan los tests de la web está al día (./scripts/lugares-web.sh).
    copia = Path(__file__).parent.parent / "web" / "tests" / "estudios.json"
    assert json.loads(copia.read_text(encoding="utf-8")) == reglas


def test_plazos_y_calendario_filtran_y_traen_turnos(index):
    rows = index.plazos(dias=30, mi_nivel=resolver_nivel("eso"), turno="discapacidad")
    assert [row["referencia"] for row in rows] == ["sin"]
    assert rows[0]["plazas_discapacidad"] == 2
    assert rows[0]["plazas_libres"] == 0
    events = index.calendar(dias=30, turno="interna")
    assert {row["referencia"] for row in events} == {"a1", "a2"}
    assert {row["plazas_internas"] for row in events} == {1, 3}


def test_compact_trae_plazas_por_turno():
    record = {"plazas": _plazas(libres=5, internas=2, general=1, intelectual=1)}
    data = compact(record)
    assert (data["plazas"], data["plazas_libres"], data["plazas_internas"]) == (9, 5, 2)
    assert data["plazas_discapacidad"] == 2
    vacio = compact({"plazas": {"convocadas": 3}})
    assert vacio["plazas_discapacidad"] is None
    assert vacio["plazas_libres"] is None


# --- CLI ---------------------------------------------------------------------------------------


def _cli(index: Index, tmp_path: Path, *args: str):
    return CliRunner().invoke(
        app,
        ["--cache-dir", str(index.path.parent), "--data-dir", str(tmp_path / "data"), *args],
    )


def test_cli_buscar_mi_nivel_avisa_y_filtra(index, tmp_path):
    result = _cli(index, tmp_path, "buscar", "--mi-nivel", "Grado", "--turno", "interna")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert {c["referencia"] for c in payload["convocatorias"]} == {"a1", "a2"}
    assert payload["filtros"]["mi_nivel"] == "grado"
    assert payload["filtros"]["turno"] == "interna"
    assert "plazas_internas" in payload["convocatorias"][0]
    assert "orientativo" in result.stderr


def test_cli_turno_no_avisa(index, tmp_path):
    result = _cli(index, tmp_path, "buscar", "--turno", "libre")
    assert result.exit_code == 0, result.output
    assert "orientativo" not in result.stderr


@pytest.mark.parametrize("command", ["buscar", "nuevas", "plazos", "calendario"])
def test_cli_valores_invalidos_salen_con_codigo_2(index, tmp_path, command):
    assert _cli(index, tmp_path, command, "--mi-nivel", "carnet").exit_code == 2
    assert _cli(index, tmp_path, command, "--turno", "nocturno").exit_code == 2


@pytest.mark.parametrize(
    ("command", "key"),
    [("nuevas", "convocatorias"), ("plazos", "plazos"), ("calendario", "eventos")],
)
def test_cli_otros_comandos_filtran(index, tmp_path, command, key):
    result = _cli(index, tmp_path, command, "--mi-nivel", "eso", "--turno", "discapacidad")
    assert result.exit_code == 0, result.output
    items = json.loads(result.stdout)[key]
    assert [item["referencia"] for item in items] == ["sin"]
    assert items[0]["plazas_discapacidad"] == 2


def test_cli_tabla_con_campos_de_turno(index, tmp_path):
    result = _cli(
        index, tmp_path, "plazos", "--turno", "interna", "--format", "table",
        "--fields", "referencia,plazas,plazas_libres,plazas_internas",
    )
    assert result.exit_code == 0, result.output
    assert "plazas_internas" in result.stdout
    assert "a2" in result.stdout


# --- MCP ---------------------------------------------------------------------------------------


@pytest.fixture
def mcp_state(index, tmp_path):
    state = State(cache=Cache(index.path.parent), data_dir=tmp_path / "data")
    mcp._STATE = state
    yield state
    mcp._STATE = None


def test_mcp_buscar_mi_nivel(mcp_state):
    result = mcp._safe(
        lambda: mcp._buscar(None, None, None, None, None, False, 20, "diplomatura", "interna")
    )
    assert {c["referencia"] for c in result["convocatorias"]} == {"a2"}
    assert result["avisos"] == [AVISO_NIVEL]


def test_mcp_plazos_turno(mcp_state):
    result = mcp._safe(lambda: mcp._plazos(30, 20, None, "discapacidad"))
    assert {p["referencia"] for p in result["plazos"]} == {"b", "c1", "sin"}
    assert "avisos" not in result


def test_mcp_valor_invalido(mcp_state):
    error = mcp._safe(lambda: mcp._plazos(30, 20, "carnet", None))["error"]
    assert error["type"] == "usage"
    assert "nivel de titulación" in error["message"]
