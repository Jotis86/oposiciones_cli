"""Convocatorias pasadas que se pueden seguir: qué entra y qué pasa si el BOE falla. Sin red."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from oposiciones import seguibles
from oposiciones.errors import UpstreamError

INGRESO = "Resolución por la que se convoca proceso selectivo para ingreso en el Cuerpo de Astrónomos."


@pytest.mark.parametrize(("titulo", "departamento", "entra"), [
    (INGRESO, "Ministerio de Transportes", True),
    ("Orden por la que se convocan pruebas selectivas para acceso", "Ministerio de Justicia", True),
    (INGRESO, "Universidades", False),
    (INGRESO, "Universidad de León", False),
    (INGRESO, "Administración Local", False),
    ("Resolución por la que se corrigen errores en la que se convoca proceso selectivo", "M", False),
    ("Resolución por la que se convoca la provisión de puesto por libre designación", "M", False),
    ("Resolución por la que se convoca concurso específico para el acceso a puestos", "M", False),
    ("Resolución por la que se aprueba la relación de admitidos al proceso selectivo", "M", False),
])
def test_que_se_puede_seguir(titulo, departamento, entra):
    assert seguibles.es_seguible({"titulo": titulo, "departamento": departamento}) is entra


def _boe(monkeypatch, falla=lambda dia: False):
    pedidos: list[date] = []

    def sumario(_fetcher, dia):
        pedidos.append(dia)
        if falla(dia):
            raise UpstreamError("no responde")
        return None if dia == date(2026, 12, 21) else SimpleNamespace(body=dia)

    monkeypatch.setattr(seguibles.boe, "fetch_sumario", sumario)
    monkeypatch.setattr(seguibles.boe, "parse_sumario", lambda body: body)
    monkeypatch.setattr(seguibles.boe, "items", lambda dia: [
        {"boe_id": f"BOE-A-{dia:%Y-%m%d}", "titulo": INGRESO, "departamento": "Ministerio"},
        {"boe_id": "otra", "titulo": "Otra cosa", "departamento": "Ministerio"},
    ])
    return pedidos


def test_listar(monkeypatch):
    pedidos = _boe(monkeypatch, falla=lambda dia: dia == date(2026, 12, 22))
    lista, avisos = seguibles.listar(None, date(2026, 12, 23), 5)
    # El 20 es domingo; el 21 no hubo BOE; el 22 falló y no para el resto.
    assert [c["fecha"] for c in lista] == ["2026-12-23", "2026-12-19"]
    assert lista[0] == {"referencia": "BOE-A-2026-1223", "titulo": INGRESO,
                        "organismo": "Ministerio", "fecha": "2026-12-23"}
    assert date(2026, 12, 20) not in pedidos
    assert "1 días" in avisos[0]


def test_listar_no_insiste_si_el_boe_no_responde(monkeypatch):
    pedidos = _boe(monkeypatch, falla=lambda dia: True)
    lista, avisos = seguibles.listar(None, date(2026, 12, 23), 100)
    assert lista == [] and avisos
    assert len(pedidos) == 5
    assert seguibles.listar(None, date(2026, 12, 23), 0) == ([], [])


def test_cuerpos_solo_si_el_titulo_habla_de_varios(monkeypatch):
    leidos: list[str] = []

    def documento(_fetcher, boe_id):
        leidos.append(boe_id)
        if boe_id == "falla":
            raise UpstreamError("no responde")
        return {"tablas": []}

    monkeypatch.setattr(seguibles.boe, "fetch_document", documento)
    monkeypatch.setattr(seguibles.boe_convocatorias, "cuerpos_de_tablas",
                        lambda _t: ["Cuerpo General Auxiliar", "Cuerpo de Gestión"])
    varios = "se convocan procesos selectivos en Cuerpos de la Administración General del Estado"
    assert seguibles._cuerpos(None, {"boe_id": "a", "titulo": INGRESO}) == {}
    assert leidos == []
    assert seguibles._cuerpos(None, {"boe_id": "b", "titulo": varios}) == {
        "cuerpos": "Cuerpo General Auxiliar; Cuerpo de Gestión"}
    assert seguibles._cuerpos(None, {"boe_id": "falla", "titulo": varios}) == {}
