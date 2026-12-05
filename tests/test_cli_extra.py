from __future__ import annotations

import json
from pathlib import Path

import httpx
from typer.testing import CliRunner

from oposiciones.cli import app
from oposiciones.http import set_default_transport

FIXTURES = Path(__file__).parent / "fixtures"
runner = CliRunner()


def invoke(built_index, tmp_path: Path, args: list[str]):
    return runner.invoke(
        app,
        [
            "--cache-dir",
            str(built_index.path.parent),
            "--data-dir",
            str(tmp_path / "data"),
            *args,
        ],
    )


def mock_sources():
    pag_xml = (FIXTURES / "pag_sample.xml").read_bytes()
    boe_xml = (FIXTURES / "boe_document.xml").read_bytes()
    boe_json = (FIXTURES / "boe_sumario.json").read_bytes()
    pdf_bytes = (FIXTURES / "oposicion.pdf").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "empleo-elastic/exportar" in url:
            return httpx.Response(200, content=pag_xml)
        if "diario_boe/xml.php" in url:
            return httpx.Response(200, content=boe_xml)
        if "datosabiertos/api/boe/sumario" in url:
            return httpx.Response(200, content=boe_json)
        if "administracion.gob.es/empleopublico" in url:
            return httpx.Response(200, content=b"<html>ok</html>")
        if "bocm.es" in url:
            return httpx.Response(200, content=pdf_bytes)
        return httpx.Response(404, content=b"not found")

    return httpx.MockTransport(handler)


def test_calendario(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["calendario", "--dias", "30"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert {item["referencia"] for item in payload["eventos"]} == {"1001", "1002", "1003"}
    assert payload["por_mes"]

    table = invoke(
        built_index, tmp_path, ["calendario", "--dias", "30", "--format", "table"]
    )
    assert table.exit_code == 0, table.output
    assert "fecha" in table.output


def test_comparar(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["comparar", "1001", "1002"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["count"] > 0
    assert any(item["campo"] == "titulo" for item in payload["diferencias"])

    table = invoke(
        built_index, tmp_path, ["comparar", "1001", "1002", "--format", "table"]
    )
    assert table.exit_code == 0, table.output
    assert "campo" in table.output


def test_detalle_y_analizar_con_boe(built_index, tmp_path):
    set_default_transport(mock_sources())
    try:
        detail = invoke(built_index, tmp_path, ["detalle", "1001", "--texto"])
        assert detail.exit_code == 0, detail.output
        payload = json.loads(detail.output)
        assert "Cuatro plazas" in payload["texto"]

        analysis = invoke(built_index, tmp_path, ["analizar", "--referencia", "1001"])
        assert analysis.exit_code == 0, analysis.output
        result = json.loads(analysis.output)
        assert result["fuente"]["tipo"] == "boe"
        assert result["extraido"]["plazas"]["valor"] == 4
        assert result["extraido"]["plazo"]["dias"] == 20
    finally:
        set_default_transport(None)


def test_analizar_boe_directo(built_index, tmp_path):
    set_default_transport(mock_sources())
    try:
        result = invoke(built_index, tmp_path, ["analizar", "BOE-A-2026-25516"])
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert payload["fuente"]["tipo"] == "boe"
    finally:
        set_default_transport(None)


def test_analizar_pdf_local(built_index, tmp_path):
    result = invoke(
        built_index,
        tmp_path,
        ["analizar", "--pdf", str(FIXTURES / "oposicion.pdf")],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["extraido"]["plazas"]["valor"] == 4
    assert payload["fuente"]["tipo"] == "pdf"


def test_analizar_pdf_remoto(built_index, tmp_path):
    set_default_transport(mock_sources())
    try:
        result = invoke(built_index, tmp_path, ["analizar", "--referencia", "1003"])
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        # Con --referencia manda la ficha del PAG (263 en la fixture), no el texto del PDF:
        # un mismo anuncio puede convocar varias categorías.
        assert payload["extraido"]["plazas"]["valor"] == 263
        assert payload["extraido"]["plazas"]["evidencia"] == "Ficha del PAG"
        assert payload["fuente"]["tipo"] == "pdf"
    finally:
        set_default_transport(None)


def test_favoritos_show_remove_clear(built_index, tmp_path):
    assert invoke(built_index, tmp_path, ["favoritos", "add", "1001"]).exit_code == 0

    shown = invoke(built_index, tmp_path, ["favoritos", "show", "1001", "--format", "text"])
    assert shown.exit_code == 0, shown.output
    assert "Oficial" in shown.output

    removed = invoke(built_index, tmp_path, ["favoritos", "remove", "1001"])
    assert removed.exit_code == 0, removed.output

    missing = invoke(built_index, tmp_path, ["favoritos", "remove", "1001"])
    assert missing.exit_code == 4

    assert invoke(built_index, tmp_path, ["favoritos", "add", "1002"]).exit_code == 0
    cleared = invoke(built_index, tmp_path, ["favoritos", "clear", "--yes"])
    assert cleared.exit_code == 0, cleared.output


def test_admin(built_index, tmp_path):
    doctor = invoke(built_index, tmp_path, ["doctor", "--audit"])
    assert doctor.exit_code == 0, doctor.output
    payload = json.loads(doctor.output)
    assert payload["index_registros"] == 4
    assert "auditoria" in payload

    listing = invoke(built_index, tmp_path, ["sources"])
    assert listing.exit_code == 0, listing.output
    assert len(json.loads(listing.output)["sources"]) >= 2

    info = invoke(built_index, tmp_path, ["cache", "info"])
    assert info.exit_code == 0, info.output

    cleared = invoke(built_index, tmp_path, ["cache", "clear", "--yes", "--source", "pag"])
    assert cleared.exit_code == 0, cleared.output

    set_default_transport(mock_sources())
    try:
        check = invoke(built_index, tmp_path, ["doctor", "--check"])
        assert check.exit_code == 0, check.output
        assert json.loads(check.output)["fuentes"]["pag"]["ok"] is True

        refreshed = invoke(built_index, tmp_path, ["actualizar"])
        assert refreshed.exit_code == 0, refreshed.output
        assert json.loads(refreshed.output)["registros"] == 4
    finally:
        set_default_transport(None)
