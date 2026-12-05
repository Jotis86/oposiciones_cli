from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from oposiciones.cache import Cache
from oposiciones.errors import ApiChangedError, UpstreamError
from oposiciones.http import Fetcher, set_default_transport
from oposiciones.providers import boe

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def reset_transport():
    yield
    set_default_transport(None)


def test_fetch_sumario_and_document(tmp_path: Path):
    sumario = (FIXTURES / "boe_sumario.json").read_bytes()
    document = (FIXTURES / "boe_document.xml").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if "sumario" in str(request.url):
            return httpx.Response(200, content=sumario)
        return httpx.Response(200, content=document)

    set_default_transport(httpx.MockTransport(handler))
    fetcher = Fetcher(Cache(tmp_path), pacing=0)
    try:
        fetched = boe.fetch_sumario(fetcher, "2026-12-04")
        assert boe.items(boe.parse_sumario(fetched.body))
        doc = boe.fetch_document(fetcher, "BOE-A-2026-25516")
        assert doc["boe_id"] == "BOE-A-2026-25516"
        assert doc["source"]["name"] == "BOE - Documento"
    finally:
        fetcher.close()


def test_items_without_2b():
    payload = {"data": {"sumario": {"diario": [{"seccion": [{"codigo": "1"}]}]}}}
    assert boe.items(payload) == []


def test_parse_sumario_invalid():
    with pytest.raises(ApiChangedError):
        boe.parse_sumario(b"no json")
    with pytest.raises(UpstreamError):
        boe.parse_sumario(json.dumps({"status": {"code": "500", "text": "boom"}}).encode())


def test_parse_document_errors():
    with pytest.raises(ApiChangedError):
        boe.parse_document(b"<documento />")
    with pytest.raises(ApiChangedError):
        boe.parse_document(b"no xml")
    with pytest.raises(ApiChangedError):
        boe.parse_document(
            b"<documento><metadatos><titulo>Sin id</titulo></metadatos></documento>"
        )


def test_title_from_item():
    assert boe.title_from_item({"titulo": "  Hola  "}) == "Hola"
