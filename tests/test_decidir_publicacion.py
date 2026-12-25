"""scripts/decidir_publicacion.py: cuándo publica cada ejecución de web.yml. Sin red."""

from __future__ import annotations

import importlib.util
import io
import re
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
WORKFLOW = (RAIZ / ".github" / "workflows" / "web.yml").read_text(encoding="utf-8")
AHORA = datetime(2026, 12, 28, 7, 35, tzinfo=timezone.utc)
SUMARIO = {"data": {"sumario": {"diario": [{"numero": "1"}]}}}
CLAVE = "ghs_secreta"

spec = importlib.util.spec_from_file_location("decidir", RAIZ / "scripts" / "decidir_publicacion.py")
assert spec and spec.loader
decidir = importlib.util.module_from_spec(spec)
spec.loader.exec_module(decidir)

SIN_BOE = ["Publicar"]
CON_BOE = ["Publicar", decidir.PASO_CON_BOE]
NADA = ["Decidir si hay que publicar"]


def http(codigo: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x", codigo, "", {}, io.BytesIO())  # type: ignore[arg-type]


@pytest.fixture
def ejecutar(monkeypatch, tmp_path):
    """Ejecuta el script con las ejecuciones previas de hoy, cada una con sus pasos correctos."""

    def _ejecutar(*previas, boe=SUMARIO, evento="workflow_dispatch", programado="no", reserva="",
                  runs=None, ahora=AHORA):
        salida = tmp_path / "salida"
        salida.write_text("")
        for clave, valor in {
            "GITHUB_EVENT_NAME": evento, "PROGRAMADO": programado, "RESERVA": reserva,
            "GITHUB_REPOSITORY": "a/b", "GH_TOKEN": CLAVE, "GITHUB_RUN_ID": "99",
            "GITHUB_OUTPUT": str(salida),
        }.items():
            monkeypatch.setenv(clave, valor)
        pedidas = []

        def leer(url, cabeceras):
            pedidas.append(url)
            if "boe.es" in url:
                assert "Authorization" not in cabeceras
                respuesta = boe
            elif "/runs?" in url:
                ids = [{"id": 99}, *({"id": n} for n in range(len(previas)))]
                respuesta = {"workflow_runs": ids} if runs is None else runs
            else:
                n = int(re.search(r"/runs/(\d+)/jobs", url)[1])
                assert n != 99
                pasos = [{"name": p, "conclusion": "success"} for p in previas[n]]
                pasos.append({"name": "Publicar", "conclusion": "skipped"})
                respuesta = {"jobs": [{"steps": pasos}, {"steps": None}]}
            if isinstance(respuesta, Exception):
                raise respuesta
            return respuesta

        assert decidir.main(ahora, leer) == 0
        _ejecutar.pedidas = pedidas
        return dict(linea.split("=") for linea in salida.read_text().split())

    return _ejecutar


AUTOMATICAS = [
    {"programado": "primero"}, {"programado": "ultimo"},
    {"evento": "schedule", "programado": "", "reserva": "30 6 * * *"},
    {"evento": "schedule", "programado": "", "reserva": decidir.ULTIMA_RESERVA},
]
ULTIMAS = [AUTOMATICAS[1], AUTOMATICAS[3]]
NO_ULTIMAS = [AUTOMATICAS[0], AUTOMATICAS[2]]


@pytest.mark.parametrize("boe", [SUMARIO, http(404)])
@pytest.mark.parametrize("programado", ["no", ""])
def test_a_mano_publica_siempre(ejecutar, boe, programado):
    salida = ejecutar(CON_BOE, boe=boe, programado=programado)
    assert salida == {"publicar": "true"}


@pytest.mark.parametrize("como", AUTOMATICAS)
def test_automatica_con_boe(ejecutar, como):
    assert ejecutar(**como)["publicar"] == "true"
    assert ejecutar(NADA, CON_BOE, **como)["publicar"] == "false"
    # Terminar en verde sin haber publicado no cuenta.
    assert ejecutar(NADA, NADA, **como)["publicar"] == "true"
    # Se publicó sin el BOE y luego ha salido.
    assert ejecutar(SIN_BOE, **como)["publicar"] == "true"


@pytest.mark.parametrize("como", AUTOMATICAS)
@pytest.mark.parametrize("boe", [SUMARIO, http(404)])
def test_una_prueba_de_telegram_no_quita_el_mensaje_del_dia(ejecutar, como, boe):
    sin_prueba = ejecutar(boe=boe, **como)
    assert ejecutar([*CON_BOE, decidir.PASO_PRUEBA], boe=boe, **como) == sin_prueba
    assert ejecutar([*CON_BOE, decidir.PASO_PRUEBA], CON_BOE, boe=boe, **como)["publicar"] == "false"


@pytest.mark.parametrize("como", NO_ULTIMAS)
def test_sin_boe_se_deja_para_el_siguiente(ejecutar, como):
    assert ejecutar(boe=http(404), **como) == {"publicar": "false"}


@pytest.mark.parametrize("como", ULTIMAS)
def test_sin_boe_el_ultimo_publica_una_vez(ejecutar, como):
    assert ejecutar(NADA, boe=http(404), **como) == {"publicar": "true"}
    assert ejecutar(SIN_BOE, boe=http(404), **como)["publicar"] == "false"


@pytest.mark.parametrize("fallo", [http(503), TimeoutError(), {"data": None}, {}])
def test_si_el_boe_falla_no_se_da_por_publicado(ejecutar, capsys, fallo):
    assert ejecutar(boe=fallo, programado="primero")["publicar"] == "false"
    assert "::warning::" in capsys.readouterr().out


@pytest.mark.parametrize("runs", [http(500), {}])
def test_si_no_se_sabe_si_se_ha_publicado_se_publica(ejecutar, capsys, runs):
    assert ejecutar(CON_BOE, programado="primero", runs=runs)["publicar"] == "true"
    salida = capsys.readouterr().out
    assert "::warning::" in salida and CLAVE not in salida


@pytest.mark.parametrize(("ahora", "sumario", "desde"), [
    ("2026-12-28T07:35", "20261228", "2026-12-27T23%3A00"),
    # Las 00:30 del 2 de julio en España: aún es día 1 en UTC.
    ("2027-07-01T22:30", "20270702", "2027-07-01T22%3A00"),
    # El día del cambio de hora, desde su medianoche (aún de invierno).
    ("2027-03-28T06:35", "20270328", "2027-03-27T23%3A00"),
])
def test_hoy_es_el_dia_en_espana(ejecutar, ahora, sumario, desde):
    ejecutar(programado="primero", ahora=datetime.fromisoformat(ahora).replace(tzinfo=timezone.utc))
    assert any(url.endswith(sumario) for url in ejecutar.pedidas)
    assert any(desde in url and "branch=main" in url for url in ejecutar.pedidas)


def test_el_workflow_y_el_script_van_a_la_par():
    for paso in (decidir.PASO_PUBLICAR, decidir.PASO_CON_BOE, decidir.PASO_PRUEBA):
        assert WORKFLOW.count(f"- name: {paso}\n") == 1
    assert re.findall(r'- cron: "([^"]+)"', WORKFLOW)[-1] == decidir.ULTIMA_RESERVA
    assert WORKFLOW.index(f"name: {decidir.PASO_PUBLICAR}\n") < WORKFLOW.index(decidir.PASO_CON_BOE)


def test_la_marca_depende_de_los_datos():
    """Si falla la lectura del sumario, se publica sin marca y la reserva vuelve a publicar."""
    paso = WORKFLOW[WORKFLOW.index(f"- name: {decidir.PASO_CON_BOE}\n"):].split("\n")[1]
    assert paso.strip() == "if: steps.datos.outputs.boe == 'true'"
    assert "sumario_guardado(" in WORKFLOW[WORKFLOW.index("id: datos"):WORKFLOW.index("exportar --out")]


@pytest.mark.parametrize("como", [AUTOMATICAS[2], AUTOMATICAS[3]])
def test_la_reserva_publica_si_a_las_9_15_salio_sin_boe(ejecutar, como):
    """08:30 no publica, 09:15 publica sin BOE y, cuando ya ha salido, la reserva vuelve a publicar."""
    assert ejecutar(NADA, SIN_BOE, **como) == {"publicar": "true"}
    assert ejecutar(NADA, SIN_BOE, CON_BOE, **como) == {"publicar": "false"}


def test_una_ejecucion_cada_vez():
    """El turno es de todo el workflow: si fuera solo del trabajo, dos casi a la vez decidirían publicar."""
    antes_de_los_trabajos = WORKFLOW[: WORKFLOW.index("\njobs:")]
    assert "\nconcurrency:\n  group: web\n  cancel-in-progress: false\n  queue: max\n" in antes_de_los_trabajos
    assert WORKFLOW.count("concurrency:") == 1


def test_solo_las_pruebas_llevan_el_paso_de_prueba():
    paso = WORKFLOW[WORKFLOW.index(f"- name: {decidir.PASO_PRUEBA}\n"):].split("\n")[1]
    assert paso.strip() == "if: inputs.prueba_telegram"
