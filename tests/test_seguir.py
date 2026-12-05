"""`seguir`: anuncios posteriores en el BOE confirmados por la cita de la convocatoria.

El BOE simulado reproduce el caso real que motivó la doble comprobación: un ministerio que
convoca dos cuerpos (Inspectores e Ingenieros Técnicos del SOIVRE) el mismo día.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from oposiciones import config
from oposiciones.cli import app
from oposiciones.commands import admin
from oposiciones.commands import seguir as seguir_cmd
from oposiciones.db import Index, refresh_states
from oposiciones.http import set_default_transport
from oposiciones.seguimiento import (
    Original,
    clasificar,
    confirmar,
    es_candidato,
    fecha_examen,
)

DEPTO = "MINISTERIO DE ECONOMÍA, COMERCIO Y EMPRESA"
INSPECTORES = "BOE-A-2025-100"
INGENIEROS = "BOE-A-2025-101"
CITA = "convocadas por Resolución de 22 de diciembre de 2025 (BOE de 29 de diciembre)"


def _doc(boe_id: str, titulo: str, parrafos: list[str], dispuesto: str, publicado: str) -> bytes:
    ps = "".join(f"<p>{p}</p>" for p in parrafos)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<documento><metadatos>
<identificador>{boe_id}</identificador><departamento>{DEPTO.title()}</departamento>
<fecha_disposicion>{dispuesto}</fecha_disposicion><fecha_publicacion>{publicado}</fecha_publicacion>
<titulo>{titulo}</titulo></metadatos><texto>{ps}</texto></documento>""".encode()


# Anuncios por día: (sección, departamento, boe_id, título, párrafos)
ANUNCIOS: dict[str, list[tuple[str, str, str, str, list[str]]]] = {
    "20260112": [
        ("2B", DEPTO, "BOE-A-2026-1",
         "Resolución de 8 de enero de 2026, de la Subsecretaría, por la que se aprueba la "
         "relación provisional de personas admitidas y excluidas y se anuncia fecha, lugar y "
         "hora de celebración del primer ejercicio del proceso selectivo para ingreso en el "
         "Cuerpo de Inspectores del SOIVRE.",
         [f"Por Resolución de 22 de diciembre de 2025 se convocaron pruebas selectivas para "
          f"ingreso en el Cuerpo de Inspectores del SOIVRE, {CITA}.",
          "El primer ejercicio se celebrará el día 14 de febrero de 2026, a las 10:00 horas.",
          "Plazo de subsanación de diez días hábiles desde el 13 de enero de 2026."]),
        # Mismo día, mismo ministerio, misma fecha de convocatoria, otro cuerpo.
        ("2B", DEPTO, "BOE-A-2026-2",
         "Resolución de 8 de enero de 2026, de la Subsecretaría, por la que se aprueba la "
         "relación provisional de personas admitidas y excluidas del proceso selectivo para "
         "ingreso en el Cuerpo de Ingenieros Técnicos del SOIVRE.",
         [f"Pruebas selectivas para ingreso en el Cuerpo de Ingenieros Técnicos del SOIVRE, "
          f"{CITA}."]),
        # Otro ministerio: ni siquiera es candidato.
        ("2B", "MINISTERIO DE HACIENDA", "BOE-A-2026-3",
         "Resolución por la que se aprueba la relación de admitidos del Cuerpo de Inspectores "
         "de Hacienda.", ["Convocadas por Resolución de 22 de diciembre de 2025."]),
    ],
    "20260302": [
        ("2B", DEPTO, "BOE-A-2026-4",
         "Resolución de 25 de febrero de 2026, de la Subsecretaría, por la que se publica la "
         "relación de personas aprobadas en la fase de oposición del proceso selectivo para "
         "ingreso en el Cuerpo de Inspectores del SOIVRE.",
         [f"Vista la propuesta del tribunal calificador de las pruebas selectivas para ingreso "
          f"en el Cuerpo de Inspectores del SOIVRE, {CITA}, se publica la relación."]),
        # Mismo cuerpo, pero de una convocatoria anterior: no la cita.
        ("2B", DEPTO, "BOE-A-2026-5",
         "Resolución por la que se publica la relación de personas aprobadas del Cuerpo de "
         "Inspectores del SOIVRE.",
         ["Pruebas selectivas para ingreso en el Cuerpo de Inspectores del SOIVRE, convocadas "
          "por Resolución de 10 de enero de 2024."]),
    ],
    "20260309": [
        ("2A", DEPTO, "BOE-A-2026-6",
         "Orden ECM/200/2026, de 5 de marzo, por la que se nombran funcionarios en prácticas "
         "del Cuerpo de Inspectores del SOIVRE.",
         ["Por Resolución de 22 de diciembre de 2025 (BOE de 29 de diciembre) se convocaron "
          "pruebas selectivas para ingreso en el Cuerpo de Inspectores del SOIVRE."]),
    ],
}
SIN_BOE = {"20260106"}  # festivo simulado: la API responde 404


def _sumario(fecha: str) -> bytes:
    secciones: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for seccion, depto, boe_id, titulo, _ in ANUNCIOS.get(fecha, []):
        item = {"identificador": boe_id, "titulo": titulo,
                "url_html": f"https://www.boe.es/diario_boe/txt.php?id={boe_id}"}
        secciones.setdefault(seccion, {}).setdefault(depto, []).append(item)
    payload = {
        "status": {"code": "200", "text": "ok"},
        "data": {"sumario": {"diario": [{
            "metadatos": {"fecha_publicacion": fecha},
            "seccion": [
                {"codigo": codigo, "departamento": [
                    {"nombre": depto, "epigrafe": [{"nombre": "Oposiciones", "item": items}]}
                    for depto, items in deptos.items()
                ]}
                for codigo, deptos in secciones.items()
            ],
        }]}},
    }
    return json.dumps(payload).encode()


def _documentos() -> dict[str, bytes]:
    docs = {
        INSPECTORES: _doc(INSPECTORES, "Resolución de 22 de diciembre de 2025, de la "
                          "Subsecretaría, por la que se convoca proceso selectivo para ingreso "
                          "en el Cuerpo de Inspectores del SOIVRE.", ["Bases."],
                          "20251222", "20251229"),
        INGENIEROS: _doc(INGENIEROS, "Resolución de 22 de diciembre de 2025, de la "
                         "Subsecretaría, por la que se convoca proceso selectivo para ingreso "
                         "en el Cuerpo de Ingenieros Técnicos del SOIVRE.", ["Bases."],
                         "20251222", "20251229"),
    }
    for anuncios in ANUNCIOS.values():
        for _, _, boe_id, titulo, parrafos in anuncios:
            docs[boe_id] = _doc(boe_id, titulo, parrafos, "20260101", "20260101")
    return docs


class BOE:
    """Transporte simulado; cuenta las peticiones de sumario por día."""

    def __init__(self) -> None:
        self.docs = _documentos()
        self.sumarios: list[str] = []
        self.fallar: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/sumario/" in url:
            fecha = url.rsplit("/", 1)[-1]
            self.sumarios.append(fecha)
            if fecha in self.fallar:
                return httpx.Response(500, content=b"error")
            if fecha in SIN_BOE or date(int(fecha[:4]), int(fecha[4:6]), int(fecha[6:])).weekday() == 6:
                return httpx.Response(404, content=b"{}")
            return httpx.Response(200, content=_sumario(fecha))
        if "xml.php" in url:
            boe_id = url.split("id=")[-1]
            if boe_id in self.docs:
                return httpx.Response(200, content=self.docs[boe_id])
        return httpx.Response(404, content=b"no")


@pytest.fixture
def boe_simulado(monkeypatch):
    monkeypatch.setattr(config, "PACING_SECONDS", 0)
    servidor = BOE()
    set_default_transport(httpx.MockTransport(servidor))
    yield servidor
    set_default_transport(None)


def _hoy(monkeypatch, value: date) -> None:
    monkeypatch.setattr(seguir_cmd, "today_madrid", lambda: value)


@pytest.fixture
def index(tmp_path: Path, sample_records) -> Index:
    base = sample_records[0]
    records = []
    for ref, boe_id, ambito in [("100", INSPECTORES, "NACIONAL"), ("101", INGENIEROS, "NACIONAL"),
                                ("200", None, "LOCAL"), ("300", "BOE-A-2025-300", "LOCAL")]:
        record = copy.deepcopy(base)
        record.update(referencia=ref, boe_id=boe_id, ambito=ambito, tipo="CONVOCATORIA",
                      titulo=f"Convocatoria {ref}", fecha_publicacion="2025-12-29",
                      enlaces={"pdf": "", "info": "", "pruebas": "", "web": ""})
        refresh_states(record, date(2025, 12, 29))
        records.append(record)
    built = Index(tmp_path / "cache" / "index.db")
    built.rebuild(records, {"name": "test", "cached": False})
    return built


def _cli(index: Index, tmp_path: Path, *args: str):
    return CliRunner().invoke(
        app,
        ["--cache-dir", str(index.path.parent), "--data-dir", str(tmp_path / "data"), *args],
    )


# --- reglas ----------------------------------------------------------------------------------

ORIGINAL = Original(
    boe_id=INSPECTORES,
    titulo="Resolución de 22 de diciembre de 2025, de la Subsecretaría, por la que se convoca "
    "proceso selectivo para ingreso en el Cuerpo de Inspectores del SOIVRE.",
    departamento=DEPTO.title(),
    fecha_disposicion=date(2025, 12, 22),
    fecha_publicacion=date(2025, 12, 29),
)


def test_palabras_propias_de_la_convocatoria():
    assert ORIGINAL.palabras == {"inspectores", "soivre"}


@pytest.mark.parametrize(
    ("texto", "titulo", "confirma"),
    [
        (f"Pruebas del Cuerpo de Inspectores del SOIVRE, {CITA}.", "", True),
        # Misma fecha, otro cuerpo del mismo ministerio.
        (f"Pruebas del Cuerpo de Ingenieros Técnicos del SOIVRE, {CITA}.", "", False),
        # El cuerpo puede venir en el título del anuncio.
        (f"Pruebas selectivas {CITA}.", "Admitidos del Cuerpo de Inspectores del SOIVRE", True),
        # Formato de orden ministerial.
        ("Pruebas del Cuerpo de Inspectores del SOIVRE, convocadas por Orden ECM/1/2025, de "
         "22 de diciembre.", "", True),
        # Cita por identificador del BOE.
        (f"Véase la convocatoria {INSPECTORES}.", "", True),
        # La fecha sin hablar de convocar: puede ser de otro acto.
        ("El tribunal se reunió el 22 de diciembre de 2025 para Inspectores del SOIVRE.", "",
         False),
        # Otra convocatoria del mismo cuerpo.
        ("Inspectores del SOIVRE, convocadas por Resolución de 10 de enero de 2024.", "", False),
        # Formato real (BOE-A-2026-2934): cita del acto sin la palabra "convoca".
        ("Cuerpo Inspectores del SOIVRE (Resolución de 22 de diciembre de 2025, BOE de 29 de "
         "diciembre)", "", True),
        # El mismo formato para el otro cuerpo (BOE-A-2026-2933).
        ("Cuerpo Ingenieros Técnicos del SOIVRE (Resolución de 22 de diciembre de 2025, BOE de "
         "29 de diciembre)", "", False),
    ],
)
def test_confirmar(texto, titulo, confirma):
    assert (confirmar(texto, ORIGINAL, titulo) is not None) is confirma


def test_es_candidato():
    base = {"boe_id": "BOE-A-2026-1", "departamento": DEPTO,
            "titulo": "Relación de admitidos del Cuerpo de Inspectores del SOIVRE"}
    assert es_candidato(base, ORIGINAL)
    assert not es_candidato({**base, "boe_id": INSPECTORES}, ORIGINAL)
    assert not es_candidato({**base, "departamento": "MINISTERIO DE HACIENDA"}, ORIGINAL)
    assert not es_candidato({**base, "titulo": "Bases del Cuerpo de Inspectores del SOIVRE"},
                            ORIGINAL)
    assert not es_candidato({**base, "titulo": "Relación de admitidos del Cuerpo de Letrados"},
                            ORIGINAL)
    con_fecha = {**base, "titulo": "Admitidos de las pruebas convocadas por Resolución de 22 "
                 "de diciembre de 2025"}
    assert es_candidato(con_fecha, ORIGINAL)
    # Los funcionarios de carrera del Estado los nombra Función Pública (sección 2A).
    nombramiento = {"boe_id": "BOE-A-2026-9", "seccion": "2A",
                    "departamento": "MINISTERIO PARA LA TRANSFORMACIÓN DIGITAL Y DE LA FUNCIÓN "
                    "PÚBLICA",
                    "titulo": "Resolución por la que se nombra personal funcionario de carrera "
                    "del Cuerpo de Inspectores del SOIVRE"}
    assert es_candidato(nombramiento, ORIGINAL)
    assert not es_candidato({**nombramiento, "seccion": "2B"}, ORIGINAL)


@pytest.mark.parametrize(
    ("titulo", "tipos"),
    [
        ("se aprueba la relación provisional de personas admitidas y excluidas y se anuncia "
         "fecha, lugar y hora de celebración del primer ejercicio",
         ["admitidos_provisional", "examen"]),
        ("se aprueba la relación definitiva de personas admitidas y excluidas",
         ["admitidos_definitiva"]),
        ("se publica la relación de personas aprobadas en la fase de oposición", ["aprobados"]),
        ("por la que se nombran funcionarios de carrera", ["nombramiento"]),
        ("por la que se modifica el Tribunal calificador", ["tribunal"]),
        ("Corrección de errores de la Resolución", ["correccion"]),
        ("Resolución de la Subsecretaría", ["otro"]),
    ],
)
def test_clasificar(titulo, tipos):
    assert clasificar(titulo) == tipos


def test_fecha_examen():
    texto = ("Plazo de subsanación desde el 13 de enero de 2026. El primer ejercicio se "
             "celebrará el día 14 de febrero de 2026, a las 10:00 horas.")
    assert fecha_examen(texto, date(2026, 1, 12)) == (
        "2026-02-14", "El primer ejercicio se celebrará el día 14 de febrero de 2026, a las "
        "10:00 horas.")
    # Fechas anteriores al anuncio no son la del examen.
    assert fecha_examen("El ejercicio se celebró el 3 de enero de 2026.", date(2026, 1, 12)) \
        is None
    assert fecha_examen("Sin fechas.", date(2026, 1, 12)) is None


# --- comando ---------------------------------------------------------------------------------


def test_seguir_encuentra_solo_lo_de_su_cuerpo_y_su_convocatoria(
    index, tmp_path, boe_simulado, monkeypatch
):
    _hoy(monkeypatch, date(2026, 1, 20))
    result = _cli(index, tmp_path, "seguir", "100")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert [e["boe_id"] for e in payload["eventos"]] == ["BOE-A-2026-1"]
    evento = payload["eventos"][0]
    assert evento["tipos"] == ["admitidos_provisional", "examen"]
    assert evento["fecha"] == "2026-01-12"
    assert evento["fecha_examen"] == "2026-02-14"
    assert "Inspectores del SOIVRE" in evento["evidencia"]
    assert payload["nuevos"] == 1
    assert payload["proximo_examen"]["fecha"] == "2026-02-14"
    assert payload["seguimiento"]["desde"] == "2025-12-30"
    assert payload["seguimiento"]["revisado_hasta"] == "2026-01-20"
    # Los domingos no se piden.
    assert not any(date(int(f[:4]), int(f[4:6]), int(f[6:])).weekday() == 6
                   for f in boe_simulado.sumarios)

    # El otro cuerpo del mismo día no recibe el anuncio de Inspectores (ni al revés).
    otro = json.loads(_cli(index, tmp_path, "seguir", "101").stdout)
    assert [e["boe_id"] for e in otro["eventos"]] == ["BOE-A-2026-2"]


def test_novedades_revisa_solo_dias_nuevos(index, tmp_path, boe_simulado, monkeypatch):
    _hoy(monkeypatch, date(2026, 1, 20))
    _cli(index, tmp_path, "seguir", "100")
    pedidos = len(boe_simulado.sumarios)

    _hoy(monkeypatch, date(2026, 3, 10))
    result = _cli(index, tmp_path, "seguir")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert [(e["referencia"], e["boe_id"]) for e in payload["novedades"]] == [
        ("100", "BOE-A-2026-4"),
        ("100", "BOE-A-2026-6"),
    ]
    assert payload["novedades"][1]["tipos"] == ["nombramiento"]
    nuevos_dias = boe_simulado.sumarios[pedidos:]
    assert min(nuevos_dias) == "20260121"

    # Sin días nuevos: ninguna novedad y ninguna petición.
    pedidos = len(boe_simulado.sumarios)
    again = json.loads(_cli(index, tmp_path, "seguir").stdout)
    assert again["novedades"] == [] and again["seguimientos"] == 1
    assert len(boe_simulado.sumarios) == pedidos

    # La ficha completa conserva todo, en orden.
    ficha = json.loads(_cli(index, tmp_path, "seguir", "100").stdout)
    assert [e["boe_id"] for e in ficha["eventos"]] == [
        "BOE-A-2026-1", "BOE-A-2026-4", "BOE-A-2026-6"]
    assert ficha["nuevos"] == 0
    assert ficha["proximo_examen"] is None


def test_lista_y_dejar(index, tmp_path, boe_simulado, monkeypatch):
    _hoy(monkeypatch, date(2026, 1, 20))
    _cli(index, tmp_path, "seguir", "100")
    lista = json.loads(_cli(index, tmp_path, "seguir", "--lista").stdout)
    assert lista["count"] == 1
    fila = lista["seguimientos"][0]
    assert (fila["referencia"], fila["eventos"], fila["ultimo_evento"]) == ("100", 1, "2026-01-12")

    tabla = _cli(index, tmp_path, "seguir", "--lista", "--format", "table")
    assert "revisado_hasta" in tabla.stdout and "100" in tabla.stdout

    assert json.loads(_cli(index, tmp_path, "seguir", "100", "--dejar").stdout) == {
        "dejado": "100"}
    assert _cli(index, tmp_path, "seguir", "100", "--dejar").exit_code == 4
    assert json.loads(_cli(index, tmp_path, "seguir", "--lista").stdout)["count"] == 0


def test_tabla_de_eventos(index, tmp_path, boe_simulado, monkeypatch):
    _hoy(monkeypatch, date(2026, 1, 20))
    result = _cli(index, tmp_path, "seguir", "100", "--format", "table")
    assert result.exit_code == 0, result.output
    assert "admitidos_provisional, examen" in result.stdout
    assert "2026-02-14" in result.stdout


def test_sin_boe_no_se_puede_seguir(index, tmp_path, boe_simulado):
    result = _cli(index, tmp_path, "seguir", "200")
    assert result.exit_code == 2
    assert "no está publicada en el BOE" in result.stderr


def test_local_avisa_de_cobertura(index, tmp_path, boe_simulado, monkeypatch):
    boe_simulado.docs["BOE-A-2025-300"] = _doc(
        "BOE-A-2025-300", "Resolución del Ayuntamiento de Vigo.", ["Anuncio."],
        "20251222", "20251229")
    _hoy(monkeypatch, date(2026, 1, 5))
    result = _cli(index, tmp_path, "seguir", "300")
    assert result.exit_code == 0, result.output
    assert "suele publicar solo el anuncio inicial" in result.stderr


def test_error_a_mitad_guarda_el_progreso(index, tmp_path, boe_simulado, monkeypatch):
    boe_simulado.fallar = {"20260115"}
    _hoy(monkeypatch, date(2026, 1, 20))
    result = _cli(index, tmp_path, "seguir", "100")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["seguimiento"]["revisado_hasta"] == "2026-01-14"
    assert [e["boe_id"] for e in payload["eventos"]] == ["BOE-A-2026-1"]
    assert "no se pudo revisar el BOE del 2026-01-15" in result.stderr

    boe_simulado.fallar = set()
    pedidos = len(boe_simulado.sumarios)
    again = json.loads(_cli(index, tmp_path, "seguir", "100").stdout)
    assert again["seguimiento"]["revisado_hasta"] == "2026-01-20"
    assert min(boe_simulado.sumarios[pedidos:]) == "20260115"


def test_offline_sin_cache_no_avanza(index, tmp_path, boe_simulado, monkeypatch):
    _hoy(monkeypatch, date(2026, 1, 20))
    result = _cli(index, tmp_path, "--offline", "seguir", "100")
    # Sin copia del documento original no se puede empezar a seguir.
    assert result.exit_code == 5
    assert "offline" in result.stderr


def test_max_dias_y_desde(index, tmp_path, boe_simulado, monkeypatch):
    _hoy(monkeypatch, date(2026, 3, 10))
    result = _cli(index, tmp_path, "seguir", "100", "--max-dias", "10")
    assert result.exit_code == 0, result.output
    assert "solo se revisan los últimos 10 días" in result.stderr
    # Los últimos 10 días empiezan el 1 de marzo, que es domingo: el primero pedido es el 2.
    assert min(boe_simulado.sumarios) == "20260302"
    assert [e["boe_id"] for e in json.loads(result.stdout)["eventos"]] == [
        "BOE-A-2026-4", "BOE-A-2026-6"]

    aviso = _cli(index, tmp_path, "seguir", "100", "--desde", "2026-01-01")
    assert "--desde solo se usa al empezar" in aviso.stderr


@pytest.mark.parametrize(
    "args",
    [["seguir", "--dejar"], ["seguir", "--desde", "2026-01-01"],
     ["seguir", "100", "--desde", "ayer"], ["seguir", "--max-dias", "0"]],
)
def test_argumentos_invalidos(index, tmp_path, args):
    assert _cli(index, tmp_path, *args).exit_code == 2


def test_progreso_en_revisiones_largas(index, tmp_path, boe_simulado, monkeypatch):
    _hoy(monkeypatch, date(2026, 3, 10))
    result = _cli(index, tmp_path, "seguir", "100")
    assert "revisando 71 días del BOE para 100" in result.stderr


# --- doctor en domingo -------------------------------------------------------------------------


def test_doctor_en_domingo_usa_el_ultimo_boe(tmp_path, boe_simulado, monkeypatch):
    monkeypatch.setattr(admin, "today_madrid", lambda: date(2026, 1, 11))  # domingo
    result = CliRunner().invoke(
        app, ["--cache-dir", str(tmp_path / "c"), "--data-dir", str(tmp_path / "d"),
              "doctor", "--check"])
    assert result.exit_code == 0, result.output
    fuentes = json.loads(result.stdout)["fuentes"]
    assert fuentes["boe"]["ok"] is True
    assert fuentes["boe"]["fecha"] == "2026-01-10"
