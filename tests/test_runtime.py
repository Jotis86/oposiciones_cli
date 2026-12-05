from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

from oposiciones.cache import Cache
from oposiciones.db import Index
from oposiciones.errors import OfflineError
from oposiciones.http import set_default_transport
from oposiciones.normalize import today
from oposiciones.runtime import State, _convocatorias_boe, _desde_boe, ensure_index

FIXTURES = Path(__file__).parent / "fixtures"


def test_ensure_index_downloads_and_reuses(tmp_path: Path):
    xml = (FIXTURES / "pag_sample.xml").read_bytes()
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "empleo-elastic" not in str(request.url):
            return httpx.Response(404, content=b"")  # BOE: días sin sumario
        calls["n"] += 1
        return httpx.Response(200, content=xml, headers={"content-type": "application/xml"})

    set_default_transport(httpx.MockTransport(handler))
    try:
        state = State(cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data")
        index = ensure_index(state)
        assert index.count() == 4
        assert calls["n"] == 1
        ensure_index(state)
        assert calls["n"] == 1
    finally:
        set_default_transport(None)


def test_ensure_index_offline_without_index(tmp_path: Path):
    state = State(
        cache=Cache(tmp_path / "cache"),
        data_dir=tmp_path / "data",
        offline=True,
    )
    with pytest.raises(OfflineError):
        ensure_index(state)


def test_ensure_index_con_boe_roto_construye_con_el_pag(tmp_path: Path):
    xml = (FIXTURES / "pag_sample.xml").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if "empleo-elastic" in str(request.url):
            return httpx.Response(200, content=xml)
        return httpx.Response(200, content=b"<html>mantenimiento</html>")

    set_default_transport(httpx.MockTransport(handler))
    try:
        state = State(cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data")
        index = ensure_index(state)
        assert index.count() == 4
        assert index.meta().get("boe_desde") is None
        assert any(w.startswith("BOE:") for w in state.warnings)
    finally:
        set_default_transport(None)


def test_actualizar_no_vuelve_a_descargar_el_boe(tmp_path: Path):
    pag_xml = (FIXTURES / "pag_sample.xml").read_bytes()
    boe_doc = (FIXTURES / "boe_document.xml").read_bytes()
    sumario = json.dumps({
        "status": {"code": "200"},
        "data": {"sumario": {"diario": [{
            "metadatos": {"fecha_publicacion": "20261204"},
            "seccion": [{"codigo": "2B", "departamento": [{
                "nombre": "ADMINISTRACIÓN LOCAL",
                "epigrafe": [{"nombre": "Personal", "item": [{
                    "identificador": "BOE-A-2026-9",
                    "titulo": "Resolución, del Ayuntamiento de Utebo (Zaragoza), "
                              "referente a la convocatoria para proveer una plaza.",
                }]}],
            }]}],
        }]}},
    }).encode()
    docs = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "empleo-elastic" in url:
            return httpx.Response(200, content=pag_xml)
        if "/sumario/" in url:
            return httpx.Response(200, content=sumario)
        if "diario_boe/xml.php" in url:
            docs["n"] += 1
            return httpx.Response(200, content=boe_doc)
        return httpx.Response(404, content=b"")

    set_default_transport(httpx.MockTransport(handler))
    try:
        first = State(cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data")
        index = ensure_index(first)
        assert index.count() == 5
        assert index.meta()["boe_desde"] == (today() - timedelta(days=7)).isoformat()
        assert docs["n"] == 1
        # `actualizar` refresca el PAG y completa los 45 días, pero los documentos son
        # inmutables: se leen de la caché y no se vuelven a descargar.
        second = State(
            cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data", refresh=True,
            boe_completo=True,
        )
        index = ensure_index(second)
        assert index.count() == 5
        assert index.meta()["boe_desde"] == (today() - timedelta(days=45)).isoformat()
        assert docs["n"] == 1
    finally:
        set_default_transport(None)


def _state(tmp_path: Path, **kwargs) -> State:
    return State(cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data", **kwargs)


def test_desde_boe_primera_vez_lee_la_ultima_semana(tmp_path: Path):
    index = Index(tmp_path / "index.db")
    index.init()
    hoy = date(2026, 12, 5)
    assert _desde_boe(_state(tmp_path), index, hoy) == hoy - timedelta(days=7)


def test_desde_boe_respeta_la_cobertura_y_completa_con_actualizar(tmp_path: Path):
    index = Index(tmp_path / "index.db")
    index.init()
    hoy = date(2026, 12, 5)
    index.set_meta("boe_desde", (hoy - timedelta(days=7)).isoformat())
    # Un comando normal no amplía el histórico por su cuenta.
    assert _desde_boe(_state(tmp_path), index, hoy) == hoy - timedelta(days=7)
    # `actualizar` sí lo completa.
    assert _desde_boe(_state(tmp_path, boe_completo=True), index, hoy) == hoy - timedelta(days=45)
    # Nunca se pide más atrás de BOE_DIAS.
    index.set_meta("boe_desde", (hoy - timedelta(days=60)).isoformat())
    assert _desde_boe(_state(tmp_path), index, hoy) == hoy - timedelta(days=45)


def test_desde_boe_migra_indices_sin_marca(tmp_path: Path):
    index = Index(tmp_path / "index.db")
    index.rebuild(
        [{
            "referencia": "BOE-A-2026-1",
            "titulo": "T",
            "fecha_publicacion": (date(2026, 12, 5) - timedelta(days=30)).isoformat(),
            "plazos": [],
            "search_text": "t",
        }],
        {"name": "test"},
    )
    # Parte de la ficha más antigua del BOE (hace 30 días) para no perder cobertura.
    assert _desde_boe(_state(tmp_path), index, date(2026, 12, 5)) == (
        date(2026, 12, 5) - timedelta(days=30)
    )


def test_convocatorias_boe_no_avanza_si_falla_un_dia(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "oposiciones.runtime.boe_convocatorias.sincronizar",
        lambda *args, **kwargs: ([], ["no se pudo leer el BOE del 2026-12-01 (x)"]),
    )
    registros, ok = _convocatorias_boe(
        _state(tmp_path), [], date(2026, 11, 28), date(2026, 12, 5)
    )
    assert registros == [] and ok is False


def test_convocatorias_boe_sigue_si_falla_un_documento(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "oposiciones.runtime.boe_convocatorias.sincronizar",
        lambda *args, **kwargs: ([], ["no se pudo leer BOE-A-2026-1 (x)"]),
    )
    _, ok = _convocatorias_boe(_state(tmp_path), [], date(2026, 11, 28), date(2026, 12, 5))
    assert ok is True


def test_ensure_index_guarda_la_cobertura_del_boe(tmp_path: Path):
    xml = (FIXTURES / "pag_sample.xml").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if "empleo-elastic" in str(request.url):
            return httpx.Response(200, content=xml)
        return httpx.Response(404, content=b"")

    set_default_transport(httpx.MockTransport(handler))
    try:
        state = _state(tmp_path)
        index = ensure_index(state)
    finally:
        set_default_transport(None)
    assert index.meta()["boe_desde"] == (today() - timedelta(days=7)).isoformat()


def test_ensure_index_con_boe_inesperado_construye_con_el_pag(tmp_path: Path, monkeypatch):
    xml = (FIXTURES / "pag_sample.xml").read_bytes()

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("oposiciones.runtime.boe_convocatorias.sincronizar", boom)
    set_default_transport(
        httpx.MockTransport(
            lambda request: httpx.Response(
                200, content=xml if "empleo-elastic" in str(request.url) else b""
            )
        )
    )
    try:
        state = State(cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data")
        assert ensure_index(state).count() == 4
        assert any("RuntimeError" in w for w in state.warnings)
    finally:
        set_default_transport(None)
