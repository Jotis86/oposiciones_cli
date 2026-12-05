"""Validación antes de cachear, copia válida ante errores y descarga de PDFs."""

from __future__ import annotations

import os
import time
from pathlib import Path

import httpx
import pytest

from oposiciones.cache import Cache
from oposiciones.errors import (
    ApiChangedError,
    BlockedError,
    NotFoundError,
    OfflineError,
    UpstreamError,
    UsageError,
)
from oposiciones.http import Fetcher, set_default_transport
from oposiciones.providers import pag
from oposiciones.runtime import State, ensure_index

FIXTURES = Path(__file__).parent / "fixtures"
URL = "https://example.com/datos.xml"
GOOD = b"<ok>1</ok>"
BAD = b"<html>Mantenimiento</html>"


@pytest.fixture(autouse=True)
def reset_transport():
    yield
    set_default_transport(None)


def validate(body: bytes) -> str:
    if not body.startswith(b"<ok>"):
        raise ApiChangedError("formato inesperado")
    return body.decode()


class Server:
    """Transporte simulado con una cola de respuestas y contador de peticiones."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self.responses = list(responses)
        self.calls = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return item


def fetcher(tmp_path: Path, server: Server, **kwargs) -> Fetcher:
    set_default_transport(httpx.MockTransport(server))
    return Fetcher(Cache(tmp_path / "cache"), pacing=0, **kwargs)


def get(f: Fetcher):
    return f.get(URL, source="test", ttl=3600, validate=validate, retries=0)


# --- 3. una respuesta inválida no sustituye a la copia buena -------------------------------


def test_respuesta_invalida_no_se_cachea_y_se_usa_la_copia_valida(tmp_path):
    server = Server(httpx.Response(200, content=GOOD), httpx.Response(200, content=BAD))
    first = get(fetcher(tmp_path, server))
    assert first.parsed == GOOD.decode()

    # Se fuerza la descarga: llega HTML con 200. Se devuelve la copia válida como "stale".
    second = get(fetcher(tmp_path, server, refresh=True))
    assert second.stale is True
    assert second.body == GOOD

    # La caché sigue teniendo la copia buena: una lectura normal no hace red.
    calls = server.calls
    third = get(fetcher(tmp_path, server))
    assert third.body == GOOD and third.stale is False
    assert server.calls == calls


def test_respuesta_invalida_sin_copia_lanza_api_changed(tmp_path):
    server = Server(httpx.Response(200, content=BAD))
    with pytest.raises(ApiChangedError):
        get(fetcher(tmp_path, server))
    assert not any((tmp_path / "cache").rglob("*.meta.json"))


def test_cache_invalida_de_una_version_anterior_se_ignora(tmp_path):
    cache = Cache(tmp_path / "cache")
    cache.put(cache.key("test", URL, None), BAD, {"source": "test", "url": URL})
    server = Server(httpx.Response(200, content=GOOD))
    result = get(fetcher(tmp_path, server))
    assert result.body == GOOD
    assert server.calls == 1


@pytest.mark.parametrize("status", [403, 429, 404, 503])
def test_errores_de_la_fuente_usan_la_copia_valida(tmp_path, status):
    server = Server(httpx.Response(200, content=GOOD), httpx.Response(status, content=b"x"))
    get(fetcher(tmp_path, server))
    result = get(fetcher(tmp_path, server, refresh=True))
    assert result.stale is True and result.body == GOOD


def test_bloqueo_sin_copia_sigue_siendo_blocked(tmp_path):
    server = Server(httpx.Response(429, content=b"x"))
    with pytest.raises(BlockedError):
        get(fetcher(tmp_path, server))
    assert server.calls == 1  # un 429 no se reintenta


def test_offline_valida_la_copia(tmp_path):
    cache = Cache(tmp_path / "cache")
    cache.put(cache.key("test", URL, None), BAD, {"source": "test", "url": URL})
    with pytest.raises(ApiChangedError):
        get(fetcher(tmp_path, Server(httpx.Response(200, content=GOOD)), offline=True))


def test_ensure_index_conserva_la_copia_del_pag_ante_html(tmp_path):
    xml = (FIXTURES / "pag_sample.xml").read_bytes()
    expected = len(pag.parse(xml))
    server = Server(httpx.Response(200, content=xml), httpx.Response(200, content=BAD))
    set_default_transport(httpx.MockTransport(server))

    state = State(cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data")
    state._fetcher = Fetcher(state.cache, pacing=0)
    assert ensure_index(state).count() == expected

    # Índice caducado y el PAG devuelve HTML: se reconstruye con la copia válida.
    refreshed = State(cache=state.cache, data_dir=tmp_path / "data", refresh=True)
    refreshed._fetcher = Fetcher(state.cache, pacing=0, refresh=True)
    assert ensure_index(refreshed).count() == expected
    assert any("copia antigua" in w for w in refreshed.warnings)

    # La caché del PAG sigue siendo XML válido.
    cached = Fetcher(state.cache, pacing=0, offline=True)
    assert len(pag.fetch(cached).parsed) == expected


# --- 4. download_binary --------------------------------------------------------------------

PDF = b"%PDF-1.4\n" + b"x" * 100
PDF_URL = "https://example.com/bases.pdf"


def test_pdf_offline_sin_copia(tmp_path):
    server = Server(httpx.Response(200, content=PDF))
    with pytest.raises(OfflineError):
        fetcher(tmp_path, server, offline=True).download_binary(PDF_URL, tmp_path / "b.pdf")
    assert server.calls == 0


def test_pdf_offline_con_copia_caducada_no_hace_red(tmp_path):
    dest = tmp_path / "b.pdf"
    dest.write_bytes(PDF)
    old = time.time() - 30 * 24 * 3600
    os.utime(dest, (old, old))
    server = Server(httpx.Response(200, content=PDF))
    assert fetcher(tmp_path, server, offline=True).download_binary(PDF_URL, dest) == len(PDF)
    assert server.calls == 0


def test_pdf_fresco_se_reutiliza_y_caducado_se_descarga(tmp_path):
    dest = tmp_path / "b.pdf"
    server = Server(httpx.Response(200, content=PDF))
    f = fetcher(tmp_path, server)
    f.download_binary(PDF_URL, dest)
    f.download_binary(PDF_URL, dest)
    assert server.calls == 1

    old = time.time() - 30 * 24 * 3600
    os.utime(dest, (old, old))
    f.download_binary(PDF_URL, dest)
    assert server.calls == 2


def test_pdf_refresh_vuelve_a_descargar(tmp_path):
    dest = tmp_path / "b.pdf"
    server = Server(httpx.Response(200, content=PDF))
    fetcher(tmp_path, server).download_binary(PDF_URL, dest)
    fetcher(tmp_path, server, refresh=True).download_binary(PDF_URL, dest)
    assert server.calls == 2


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(404, content=b"no"), NotFoundError),
        (httpx.Response(500, content=b"no"), UpstreamError),
        (httpx.Response(429, content=b"no"), BlockedError),
        (httpx.ConnectError("sin red"), UpstreamError),
        (httpx.ReadTimeout("lento"), UpstreamError),
        (httpx.Response(200, content=b"<html>No es un PDF</html>",
                        headers={"content-type": "text/html"}), NotFoundError),
    ],
)
def test_pdf_errores_tipados_y_sin_restos(tmp_path, response, error):
    dest = tmp_path / "b.pdf"
    with pytest.raises(error):
        fetcher(tmp_path, Server(response)).download_binary(PDF_URL, dest)
    assert not dest.exists()
    assert not dest.with_suffix(".pdf.part").exists()


def test_pdf_demasiado_grande(tmp_path):
    dest = tmp_path / "b.pdf"
    with pytest.raises(UsageError):
        fetcher(tmp_path, Server(httpx.Response(200, content=PDF))).download_binary(
            PDF_URL, dest, max_bytes=50
        )
    assert not dest.exists()


def test_pdf_invalido_no_borra_la_copia_anterior(tmp_path):
    dest = tmp_path / "b.pdf"
    dest.write_bytes(PDF)
    server = Server(httpx.Response(200, content=b"<html>error</html>"))
    with pytest.raises(NotFoundError):
        fetcher(tmp_path, server, refresh=True).download_binary(PDF_URL, dest)
    assert dest.read_bytes() == PDF


def test_cli_analizar_pdf_404_sale_con_codigo_4(tmp_path):
    from typer.testing import CliRunner

    from oposiciones.cli import app

    set_default_transport(httpx.MockTransport(lambda r: httpx.Response(404, content=b"no")))
    result = CliRunner().invoke(
        app,
        ["--cache-dir", str(tmp_path / "c"), "--data-dir", str(tmp_path / "d"),
         "analizar", "--pdf", "https://example.com/no-existe.pdf"],
    )
    assert result.exit_code == 4, result.output
    assert "not_found" in result.stderr
