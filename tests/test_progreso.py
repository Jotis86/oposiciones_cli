"""Barras de progreso: solo en terminal, con tiempo restante y sin ensuciar la salida."""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import httpx
import pytest

from oposiciones import progreso
from oposiciones.cache import Cache
from oposiciones.http import set_default_transport
from oposiciones.runtime import State, _cabecera, _convocatorias_boe, ensure_index

FIXTURES = Path(__file__).parent / "fixtures"


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def _pantalla(texto: str) -> list[str]:
    """Lo que queda en pantalla: cada \\r sobrescribe la línea."""
    return [linea.split("\r")[-1].replace("\x1b[K", "") for linea in texto.split("\n")]


def test_interactivo(monkeypatch):
    monkeypatch.delenv("OPOSICIONES_PROGRESO", raising=False)
    assert progreso.interactivo(_Terminal()) is True
    assert progreso.interactivo(io.StringIO()) is False
    monkeypatch.setenv("OPOSICIONES_PROGRESO", "0")
    assert progreso.interactivo(_Terminal()) is False
    monkeypatch.setenv("OPOSICIONES_PROGRESO", "1")
    assert progreso.interactivo(io.StringIO()) is True


def test_barra_en_terminal():
    salida = _Terminal()
    barra = progreso.Barra("BOE", 4, "anuncios", stream=salida, activo=True)
    barra.avanza(1)
    assert "  25%  1/4 anuncios" in barra.linea()
    barra.avanza(4)
    barra.fin("4 convocatorias")
    barra.fin("otra vez")  # cerrar dos veces no escribe nada más
    lineas = _pantalla(salida.getvalue())
    assert lineas[0].startswith("BOE        ✓ 4 convocatorias · ")
    assert lineas[1:] == [""]


def test_barra_sin_terminal_solo_avisa():
    salida = io.StringIO()
    barra = progreso.Barra("BOE", 753, "anuncios", stream=salida, activo=False,
                           aviso="leyendo 753 anuncios")
    barra.avanza(100)
    barra.fin("hecho")
    assert salida.getvalue() == "leyendo 753 anuncios\n"


def test_tiempo_restante(monkeypatch):
    reloj = iter([0.0, 10.0, 10.0, 10.0])
    monkeypatch.setattr(progreso.time, "monotonic", lambda: next(reloj))
    barra = progreso.Barra("BOE", 100, stream=_Terminal(), activo=False)
    barra.n = 10  # 10 en 10 s: quedan 90 s
    assert barra.restante() == "~2 min"
    barra.n = 100
    assert barra.restante() is None


def test_duracion():
    assert progreso.duracion(0.2) == "1 s"
    assert progreso.duracion(42) == "42 s"
    assert progreso.duracion(95) == "2 min"


def test_paso():
    salida = _Terminal()
    paso = progreso.Paso("PAG", "descargando", stream=salida, activo=True)
    paso.fin("10.000 convocatorias")
    assert _pantalla(salida.getvalue())[0].startswith("PAG        ✓ 10.000 convocatorias · ")
    salida = _Terminal()
    progreso.Paso("PAG", "descargando", stream=salida, activo=True).falla("sin conexión")
    assert _pantalla(salida.getvalue())[0] == "PAG        ✗ sin conexión"
    silencio = io.StringIO()
    progreso.Paso("PAG", "descargando", stream=silencio, activo=False).fin("x")
    assert silencio.getvalue() == ""


def test_cabecera(tmp_path: Path, monkeypatch):
    state = State(cache=Cache(tmp_path), data_dir=tmp_path)
    assert _cabecera(state, habia_indice=False).startswith("Primera vez")
    state.boe_completo = True
    assert "8-10 minutos" in _cabecera(state, habia_indice=True)
    state.boe_completo = False
    assert "BOE reciente" in _cabecera(state, habia_indice=True)
    salida = _Terminal()
    progreso.cabecera("hola", stream=salida)
    assert salida.getvalue() == "hola\n"
    monkeypatch.setenv("OPOSICIONES_PROGRESO", "0")
    silencio = _Terminal()
    progreso.cabecera("hola", stream=silencio)
    assert silencio.getvalue() == ""


def test_construir_el_indice_muestra_las_fases(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.setenv("OPOSICIONES_PROGRESO", "1")
    xml = (FIXTURES / "pag_sample.xml").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if "empleo-elastic" in str(request.url):
            return httpx.Response(200, content=xml)
        return httpx.Response(404, content=b"")  # sin BOE: domingos o sin red

    set_default_transport(httpx.MockTransport(handler))
    try:
        ensure_index(State(cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data"))
    finally:
        set_default_transport(None)
    pantalla = _pantalla(capsys.readouterr().err)
    assert pantalla[0].startswith("Primera vez")
    assert any(linea.startswith("PAG        ✓") for linea in pantalla)
    assert any(linea.startswith("BOE días   ✓") for linea in pantalla)
    assert any(linea.startswith("Índice     ✓") for linea in pantalla)


def test_barras_se_cierran_si_falla_el_boe(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.setenv("OPOSICIONES_PROGRESO", "1")

    def sincronizar(fetcher, desde, hasta, conocidos, progreso=None, dudosos=None,
                    progreso_dias=None, correcciones=None):
        progreso_dias(1, 5)
        raise RuntimeError("roto")

    monkeypatch.setattr("oposiciones.runtime.boe_convocatorias.sincronizar", sincronizar)
    state = State(cache=Cache(tmp_path / "cache"), data_dir=tmp_path / "data")
    registros, ok = _convocatorias_boe(state, [], date(2026, 12, 1), date(2026, 12, 5))
    assert registros == [] and ok is False
    err = capsys.readouterr().err
    assert err.endswith("\n")  # la barra no se queda a medias
    assert "interrumpido" in _pantalla(err)[0]


@pytest.mark.parametrize("dias", [1, 7])
def test_sincronizar_informa_de_los_dias(monkeypatch, dias):
    from oposiciones.providers import boe_convocatorias as bc

    monkeypatch.setattr(bc.boe, "fetch_sumario", lambda f, d: None)
    vistos: list[tuple[int, int]] = []
    desde = date(2026, 11, 30)  # lunes
    bc.sincronizar(None, desde, date.fromordinal(desde.toordinal() + dias - 1), set(),  # type: ignore[arg-type]
                   progreso_dias=lambda n, total: vistos.append((n, total)))
    laborables = dias if dias < 7 else 6  # el domingo no hay BOE
    assert vistos == [(n, laborables) for n in range(1, laborables + 1)]
