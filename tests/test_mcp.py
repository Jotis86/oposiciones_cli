"""Servidor MCP: herramientas registradas, resultados, errores y avisos.

Las funciones internas se prueban sin el paquete ``mcp``; los tests de extremo a extremo
(registro y ``call_tool``) se saltan si el extra no está instalado.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import threading
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from oposiciones import mcp
from oposiciones.cache import Cache
from oposiciones.errors import UpstreamError
from oposiciones.http import Fetcher, set_default_transport
from oposiciones.normalize import today
from oposiciones.runtime import State

FIXTURES = Path(__file__).parent / "fixtures"

TOOLS = {
    "oposiciones_nuevas",
    "oposiciones_buscar",
    "oposiciones_detalle",
    "oposiciones_plazos",
    "oposiciones_calendario",
    "oposiciones_analizar",
    "oposiciones_comparar",
    "oposiciones_stats",
    "oposiciones_favoritos_listar",
    "oposiciones_seguimiento",
    "oposiciones_agenda",
}


def _handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if "diario_boe/xml.php" in url:
        return httpx.Response(200, content=(FIXTURES / "boe_document.xml").read_bytes())
    if url.endswith("bases.pdf"):
        return httpx.Response(200, content=(FIXTURES / "oposicion.pdf").read_bytes())
    return httpx.Response(404, content=b"no")


@pytest.fixture
def state(built_index, tmp_path):
    set_default_transport(httpx.MockTransport(_handler))
    current = State(cache=Cache(built_index.path.parent), data_dir=tmp_path / "data")
    current._fetcher = Fetcher(current.cache, pacing=0)
    mcp._STATE = current
    yield current
    mcp._STATE = None
    set_default_transport(None)


def call_raw(name: str, **arguments: Any) -> tuple[dict[str, Any], bool, str]:
    """Llama a la herramienta como un cliente MCP: (structuredContent, isError, texto)."""
    pytest.importorskip("mcp.server.mcpserver")
    result = asyncio.run(mcp._build().call_tool(name, arguments))
    content = result.structured_content
    assert isinstance(content, dict), result
    text = "".join(getattr(block, "text", "") for block in result.content)
    return content, bool(result.is_error), text


def call(name: str, **arguments: Any) -> dict[str, Any]:
    """Como ``call_raw``, pero comprueba que ``isError`` coincide con la presencia de error."""
    content, is_error, _ = call_raw(name, **arguments)
    assert is_error == ("error" in content), (is_error, content)
    return content


# --- registro ----------------------------------------------------------------------------


def test_registra_todas_las_herramientas():
    pytest.importorskip("mcp.server.mcpserver")
    tools = asyncio.run(mcp._build().list_tools())
    assert {tool.name for tool in tools} == TOOLS
    assert all(tool.description for tool in tools)


def test_main_sin_extra_avisa(monkeypatch, capsys):
    def no_mcp() -> None:
        raise ImportError("mcp")

    monkeypatch.setattr(mcp, "_build", no_mcp)
    with pytest.raises(SystemExit) as exc:
        mcp.main()
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "mcp 2.x" in err and "oposiciones-cli[mcp]" in err


# --- resultados ------------------------------------------------------------------------------


def test_buscar(state):
    result = call("oposiciones_buscar", texto="oficial", limite=5)
    assert result["count"] >= 1
    assert {"referencia", "estado", "dias_restantes", "cierre"} <= set(result["convocatorias"][0])
    assert "avisos" not in result


def test_buscar_limite_acotado(state):
    assert call("oposiciones_buscar", limite=1000)["count"] <= 100


def test_buscar_grupo_b_avisa(state):
    result = call("oposiciones_buscar", grupo="b")
    assert {c["grupo_codigo"] for c in result["convocatorias"]} <= {"C1"}
    assert any("no distingue el grupo B" in aviso for aviso in result["avisos"])


def test_los_avisos_no_se_arrastran_a_la_siguiente_llamada(state):
    call("oposiciones_buscar", grupo="B")
    assert "avisos" not in call("oposiciones_buscar", grupo="C1")


def test_nuevas(state):
    result = call("oposiciones_nuevas", dias=7, limite=5)
    assert result["count"] >= 1
    assert result["desde"] <= result["hasta"]


def test_detalle(state):
    result = call("oposiciones_detalle", referencia="1001")
    assert result["referencia"] == "1001"
    assert "raw" not in result
    assert result["estado"] == "abierto"


def test_plazos_y_calendario(state):
    plazos = call("oposiciones_plazos", dias=30, limite=10)
    assert {p["referencia"] for p in plazos["plazos"]} == {"1001", "1003"}
    assert all(p["estado"] == "abierto" for p in plazos["plazos"])
    calendario = call("oposiciones_calendario", dias=30)
    assert calendario["count"] == len(calendario["eventos"])
    assert calendario["por_mes"]


def test_comparar(state):
    result = call("oposiciones_comparar", a="1001", b="1002")
    assert result["a"]["referencia"] == "1001"
    assert result["count"] == len(result["diferencias"]) > 0


def test_stats(state):
    result = call("oposiciones_stats", por="grupo")
    assert result["por"] == "grupo"
    assert result["totales"]["convocatorias"] >= 1


def test_favoritos(state):
    state.user.add("1001", nota="mirar")
    state.user.add("9999")
    result = call("oposiciones_favoritos_listar")
    rows = {row["referencia"]: row for row in result["favoritos"]}
    assert rows["1001"]["en_indice"] is True and rows["1001"]["estado"] == "abierto"
    assert rows["9999"]["en_indice"] is False


def test_analizar_boe(state):
    result = call("oposiciones_analizar", pdf_url="https://www.boe.es/x/BOE-A-2026-1.pdf")
    assert result["fuente"]["tipo"] == "boe"
    assert result["extraido"]["tasa"]["valor"] == 15.5


def test_analizar_pdf(state):
    pytest.importorskip("pypdf")
    result = call("oposiciones_analizar", pdf_url="https://example.com/bases.pdf")
    assert result["fuente"]["tipo"] == "pdf"
    assert result["extraido"]["plazas"]["valor"] == 4


# --- errores con el mismo formato que la CLI ---------------------------------------------------


@pytest.mark.parametrize(
    ("name", "arguments", "error_type", "exit_code"),
    [
        ("oposiciones_detalle", {"referencia": "no-existe"}, "not_found", 4),
        ("oposiciones_comparar", {"a": "1001", "b": "no-existe"}, "not_found", 4),
        ("oposiciones_analizar", {"referencia": "no-existe"}, "not_found", 4),
        ("oposiciones_analizar", {}, "usage", 2),
        ("oposiciones_analizar", {"pdf_url": "https://example.com/falta.pdf"}, "not_found", 4),
        ("oposiciones_buscar", {"grupo": "Z9"}, "usage", 2),
        ("oposiciones_stats", {"por": "color"}, "usage", 2),
        ("oposiciones_stats", {"desde": "01/2026"}, "usage", 2),
    ],
)
def test_errores(state, name, arguments, error_type, exit_code):
    error = call(name, **arguments)["error"]
    assert error["type"] == error_type
    assert error["exit_code"] == exit_code
    assert error["message"]


def test_error_inesperado_no_filtra_detalles(state, monkeypatch):
    def boom(*_: Any, **__: Any) -> Any:
        raise RuntimeError("ruta/secreta")

    monkeypatch.setattr(mcp, "_buscar", boom)
    error = call("oposiciones_buscar")["error"]
    assert error == {"type": "internal", "message": "RuntimeError"}


def test_aviso_de_indice_antiguo_llega_al_agente(state, monkeypatch):
    def con_aviso() -> dict[str, Any]:
        state.warnings.append("el índice se ha construido con una copia antigua del PAG")
        return {"ok": True}

    assert mcp._safe(con_aviso)["avisos"] == [
        "el índice se ha construido con una copia antigua del PAG"
    ]
    assert state.warnings == []


def test_offline_sin_indice_tiene_su_tipo(tmp_path):
    current = State(cache=Cache(tmp_path / "vacia"), data_dir=tmp_path / "data", offline=True)
    mcp._STATE = current
    try:
        error = mcp._safe(lambda: mcp._buscar(None, None, None, None, None, False, 5))["error"]
    finally:
        mcp._STATE = None
    assert error["type"] == "offline"
    assert error["exit_code"] == 5


def test_error_marcado_con_is_error_y_legible_como_texto(state):
    content, is_error, text = call_raw("oposiciones_detalle", referencia="no-existe")
    assert is_error is True
    assert content["error"]["type"] == "not_found"
    # El modelo ve el mismo JSON aunque el cliente ignore structuredContent.
    assert json.loads(text) == content


def test_exito_sin_is_error(state):
    content, is_error, text = call_raw("oposiciones_buscar", limite=1)
    assert is_error is False
    assert "error" not in content
    assert json.loads(text)["count"] == content["count"]


def test_seguimiento_solo_lee_lo_guardado(state):
    assert call("oposiciones_seguimiento") == {"seguimientos": [], "count": 0}
    error = call("oposiciones_seguimiento", referencia="1001")["error"]
    assert error["type"] == "not_found"
    state.user.follow("1001", "BOE-A-2026-1", "Oficial", "LOCAL", "2026-01-01")
    state.user.add_events("1001", [{"boe_id": "BOE-A-2026-9", "fecha": "2026-02-01",
                                    "tipos": ["aprobados"], "titulo": "Aprobados"}])
    result = call("oposiciones_seguimiento", referencia="1001")
    assert result["count"] == 1
    assert result["eventos"][0]["tipos"] == ["aprobados"]
    assert call("oposiciones_seguimiento")["seguimientos"][0]["eventos"] == 1


def test_agenda(state):
    assert call("oposiciones_agenda") == {"eventos": [], "count": 0}
    state.user.add("1001")
    result = call("oposiciones_agenda", dias=30)
    assert [(e["referencia"], e["tipo"]) for e in result["eventos"]] == [("1001", "cierre")]
    assert call("oposiciones_agenda", dias=-1)["error"]["type"] == "usage"


# --- primera vez: el índice se prepara sin bloquear la llamada ----------------------------


@pytest.fixture
def sin_indice(tmp_path, monkeypatch):
    """Servidor con la caché vacía y un ``ensure_index`` falso que controla el test."""
    current = State(cache=Cache(tmp_path / "vacia"), data_dir=tmp_path / "data")
    mcp._STATE = current
    monkeypatch.setitem(mcp._PREPARACION, "hilo", None)
    monkeypatch.setitem(mcp._PREPARACION, "error", None)
    yield current
    hilo = mcp._PREPARACION["hilo"]
    if hilo is not None:
        hilo.join(timeout=5)
    mcp._STATE = None


def test_primera_vez_responde_ya_y_prepara_en_segundo_plano(sin_indice, built_index, monkeypatch):
    continuar = threading.Event()
    llamadas: list[str] = []

    def construye(state: State) -> Any:
        llamadas.append("construye")
        continuar.wait(timeout=5)
        shutil.copy(built_index.path, state.index_path)
        return state.index

    monkeypatch.setattr(mcp, "ensure_index", construye)
    primera = call_raw("oposiciones_buscar", texto="oficial")
    content, is_error, text = primera
    assert is_error is True
    assert content["error"]["type"] == "preparing_index"
    assert content["error"]["exit_code"] == 5
    assert content["error"]["reintenta_en_segundos"] == 60
    assert "1-2 minutos" in content["error"]["message"]
    assert json.loads(text) == content
    # Mientras trabaja, otra llamada no lanza un segundo hilo.
    assert call("oposiciones_nuevas")["error"]["type"] == "preparing_index"
    assert llamadas == ["construye"]


def test_primera_vez_despues_de_preparar_responde_con_datos(sin_indice, built_index, monkeypatch):
    def construye(state: State) -> Any:
        if not state.index_path.exists() or state.index.count() == 0:
            shutil.copy(built_index.path, state.index_path)
        return state.index

    monkeypatch.setattr(mcp, "ensure_index", construye)
    assert call("oposiciones_buscar", texto="oficial")["error"]["type"] == "preparing_index"
    mcp._PREPARACION["hilo"].join(timeout=5)
    result = call("oposiciones_buscar", texto="oficial", limite=5)
    assert result["count"] >= 1


def test_primera_vez_si_falla_la_preparacion_lo_dice_y_reintenta(sin_indice, monkeypatch):
    intentos: list[int] = []

    def falla(state: State) -> Any:
        intentos.append(1)
        raise UpstreamError("sin red")

    monkeypatch.setattr(mcp, "ensure_index", falla)
    assert call("oposiciones_buscar")["error"]["type"] == "preparing_index"
    mcp._PREPARACION["hilo"].join(timeout=5)
    error = call("oposiciones_buscar")["error"]
    assert error["type"] == "upstream_unavailable"
    assert "sin red" in error["message"]
    # La siguiente llamada vuelve a intentarlo.
    assert call("oposiciones_buscar")["error"]["type"] == "preparing_index"
    mcp._PREPARACION["hilo"].join(timeout=5)
    assert len(intentos) == 2


def test_offline_sin_indice_no_arranca_ningun_hilo(tmp_path, monkeypatch):
    monkeypatch.setitem(mcp._PREPARACION, "hilo", None)
    current = State(cache=Cache(tmp_path / "vacia"), data_dir=tmp_path / "data", offline=True)
    mcp._STATE = current
    try:
        error = mcp._safe(lambda: mcp._buscar(None, None, None, None, None, False, 5))["error"]
    finally:
        mcp._STATE = None
    assert error["type"] == "offline"
    assert mcp._PREPARACION["hilo"] is None


# --- cobertura del BOE en cada respuesta ----------------------------------------------------


def test_cobertura_parcial_llega_estructurada_y_en_texto(state, built_index):
    desde = today() - timedelta(days=7)
    built_index.set_meta("boe_desde", desde.isoformat())
    result = call("oposiciones_buscar", limite=1)
    assert result["cobertura_boe"] == {
        "boe_dias": 7,
        "boe_dias_total": 45,
        "completa": False,
        "boe_desde": desde.isoformat(),
    }
    assert any("últimos 7 de 45 días" in aviso for aviso in result["avisos"])


def test_cobertura_completa_no_avisa(state, built_index):
    built_index.set_meta("boe_desde", (today() - timedelta(days=45)).isoformat())
    result = call("oposiciones_buscar", limite=1)
    assert result["cobertura_boe"]["completa"] is True
    assert result["cobertura_boe"]["boe_dias"] == 45
    assert "avisos" not in result


def test_sin_fichas_del_boe_no_hay_cobertura(state):
    assert "cobertura_boe" not in call("oposiciones_buscar", limite=1)


def test_la_cobertura_no_se_arrastra_ni_sale_en_errores(state, built_index):
    built_index.set_meta("boe_desde", (today() - timedelta(days=7)).isoformat())
    assert "cobertura_boe" in call("oposiciones_buscar", limite=1)
    assert "cobertura_boe" not in call("oposiciones_detalle", referencia="no-existe")
    # Una herramienta que no lee el índice no hereda la cobertura de la llamada anterior.
    assert "cobertura_boe" not in call("oposiciones_seguimiento")
