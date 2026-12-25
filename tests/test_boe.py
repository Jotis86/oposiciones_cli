from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from oposiciones.cache import Cache
from oposiciones.errors import OposicionesError
from oposiciones.http import Fetcher
from oposiciones.providers import boe

FIXTURES = Path(__file__).parent / "fixtures"


def test_extract_boe_id():
    assert boe.extract_boe_id("https://www.boe.es/boe/dias/2026/12/04/pdfs/BOE-A-2026-25516.pdf") == (
        "BOE-A-2026-25516"
    )
    assert boe.extract_boe_id("no hay id") is None


def test_items():
    payload = json.loads((FIXTURES / "boe_sumario.json").read_text("utf-8"))
    items = boe.items(payload)
    assert len(items) == 1
    assert items[0]["boe_id"] == "BOE-A-2026-25516"
    assert items[0]["departamento"] == "ADMINISTRACIÓN LOCAL"
    assert items[0]["url_xml"].endswith("BOE-A-2026-25516")


def test_parse_sumario():
    payload = boe.parse_sumario((FIXTURES / "boe_sumario.json").read_bytes())
    assert payload["status"]["code"] == "200"


def test_parse_document():
    document = boe.parse_document((FIXTURES / "boe_document.xml").read_bytes())
    assert document["boe_id"] == "BOE-A-2026-25516"
    assert document["organismo"] == "ADMINISTRACIÓN LOCAL"
    assert document["fecha_publicacion"] == "2026-12-04"
    assert "Cuatro plazas" in document["texto"]
    assert document["notas"]


def test_tablas_del_documento_y_plazas_de_tablas():
    from oposiciones.providers import boe_convocatorias as bc

    xml = """<?xml version="1.0" encoding="UTF-8"?><documento><metadatos>
    <identificador>BOE-A-2026-1</identificador><titulo>Resolución</titulo>
    <departamento>Ministerio</departamento><fecha_publicacion>20261201</fecha_publicacion>
    </metadatos><texto>
    <p>Las plazas convocadas se ajustan a lo dispuesto en los siguientes cuadros:</p>
    <p>Turno libre</p>
    <table><caption><p>Número de plazas convocadas</p></caption>
      <thead><tr><th>Acceso general</th><th>Discapacidad</th><th>Total</th></tr></thead>
      <tbody><tr><td>1.309</td><td>141</td><td>1.450</td></tr></tbody></table>
    <table><caption><p>Reales decretos de oferta por los que se autorizan las plazas</p></caption>
      <thead><tr><th>Año del real decreto</th><th>Acceso general</th><th>Total</th></tr></thead>
      <tbody><tr><td>2026</td><td>1.309</td><td>1.450</td></tr></tbody></table>
    <p>Promoción interna</p>
    <table><thead><tr><th>Acceso general</th><th>Discapacidad</th><th>Total</th></tr></thead>
      <tbody><tr><td>20</td><td>2</td><td>22</td></tr></tbody></table>
    <p>Distribución territorial de plazas</p>
    <table><thead><tr><th>Provincia</th><th>Total</th></tr></thead>
      <tbody><tr><td>Madrid</td><td>900</td></tr></tbody></table>
    </texto></documento>""".encode()
    documento = boe.parse_document(xml)
    assert len(documento["tablas"]) == 4
    assert documento["tablas"][0]["titulo"] == "Número de plazas convocadas"
    assert documento["tablas"][0]["cabecera"] == ["Acceso general", "Discapacidad", "Total"]
    assert documento["tablas"][0]["filas"] == [["1.309", "141", "1.450"]]
    # Suma las de plazas convocadas; no las de años de oferta ni la territorial.
    assert bc.plazas_de_tablas(documento["tablas"]) == 1472
    assert bc.plazas_de_tablas([]) is None
    # Una tabla que no se entiende: no se da total.
    rara = [{"titulo": "Número de plazas convocadas", "contexto": "", "cabecera": ["Total"],
             "filas": [["muchas"]]}]
    assert bc.plazas_de_tablas(rara) is None


def test_plazas_escritas_con_palabras():
    from oposiciones.providers import boe_convocatorias as bc

    texto = "Convocar pruebas selectivas para la cobertura de nueve plazas de Personal Técnico."
    assert bc._total_plazas(texto) == 9


def test_grupos_de_tablas():
    from oposiciones.providers import boe_convocatorias as bc

    tablas = [
        {"titulo": "", "contexto": "", "cabecera": ["Cuerpo/Escala", "Subgrupo", "Anexo"],
         "filas": [["Cuerpo General Auxiliar", "C2", "I"], ["Cuerpo General Auxiliar", "C2", "II"],
                   ["Cuerpo General Administrativo", "C1", "III"], ["Cuerpo de Gestión", "A2", "VII"],
                   ["Nota", "ver anexo", ""]]},
        {"titulo": "", "contexto": "", "cabecera": ["Acceso general", "Total"], "filas": [["5", "5"]]},
    ]
    assert bc.grupos_de_tablas(tablas) == ["C2", "C1", "A2"]
    assert bc.grupos_de_tablas([]) == []


@pytest.mark.parametrize(("respuesta", "leido"), [
    (httpx.Response(200, content=(FIXTURES / "boe_sumario.json").read_bytes()), True),
    (httpx.Response(404), False),
    (httpx.Response(503), False),
    (httpx.Response(200, content=b"<html>mantenimiento</html>"), False),
])
def test_sumario_guardado(tmp_path, monkeypatch, respuesta, leido):
    """Solo si la actualización leyó de verdad el sumario; después no se usa la red."""
    monkeypatch.setattr("oposiciones.http.time.sleep", lambda _: None)
    cache = Cache(tmp_path)
    assert boe.sumario_guardado(cache, date(2026, 12, 28)) is False
    with Fetcher(cache, pacing=0, transport=httpx.MockTransport(lambda r: respuesta)) as fetcher:
        try:
            boe.fetch_sumario(fetcher, date(2026, 12, 28))
        except OposicionesError:
            pass
    assert boe.sumario_guardado(cache, date(2026, 12, 28)) is leido
    assert boe.sumario_guardado(cache, date(2026, 12, 29)) is False
