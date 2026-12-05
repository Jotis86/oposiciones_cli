"""`agenda` (fechas del usuario y .ics) y `panel` (resumen del día)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from typer.testing import CliRunner

from oposiciones import agenda as agenda_mod
from oposiciones import ics
from oposiciones.cli import app
from oposiciones.db import UserStore
from oposiciones.normalize import today

HOY = today()


def _d(dias: int) -> str:
    return (HOY + timedelta(days=dias)).isoformat()


def _cli(index, tmp_path: Path, *args: str):
    return CliRunner().invoke(
        app, ["--cache-dir", str(index.path.parent), "--data-dir", str(tmp_path / "data"), *args]
    )


def _user(tmp_path: Path) -> UserStore:
    return UserStore(tmp_path / "data" / "oposiciones.db")


# --- iCalendar ---------------------------------------------------------------------------------


def test_ics_formato():
    evento = ics.Evento(
        uid="1001-cierre-2026-12-07@oposiciones-cli",
        fecha=date(2026, 12, 7),
        titulo="Cierra plazo: Técnico/a; Administración, General " + "á" * 60,
        descripcion="Línea 1\nLínea 2",
        url="https://www.boe.es/x.pdf",
        aviso_dias=3,
    )
    texto = ics.calendario([evento], ahora=datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc))
    crudo = texto.encode("utf-8")
    assert crudo.endswith(b"\r\n") and b"\n" not in crudo.replace(b"\r\n", b"")
    assert max(len(linea) for linea in crudo.split(b"\r\n")) <= 75
    desplegado = texto.replace("\r\n ", "")
    assert r"SUMMARY:Cierra plazo: Técnico/a\; Administración\, General " in desplegado
    assert r"DESCRIPTION:Línea 1\nLínea 2" in desplegado
    assert "DTSTART;VALUE=DATE:20261207" in desplegado
    assert "DTEND;VALUE=DATE:20261208" in desplegado
    assert "DTSTAMP:20261205T090000Z" in desplegado
    assert "TRIGGER:-P3D" in desplegado
    # Ningún carácter UTF-8 partido por el plegado de líneas.
    assert all(linea.decode("utf-8") for linea in crudo.split(b"\r\n") if linea)


def test_ics_vacio_y_sin_aviso():
    texto = ics.calendario([ics.Evento("x@y", date(2026, 1, 1), "Abre plazo: X")])
    assert texto.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")
    assert "VALARM" not in texto
    assert ics.calendario([]).count("VEVENT") == 0


# --- fechas del usuario -------------------------------------------------------------------------


def test_fechas_de_favoritos_y_examenes(built_index, tmp_path):
    user = _user(tmp_path)
    for ref in ("1001", "1002", "1003", "no-existe"):
        user.add(ref)
    user.follow("1001", "BOE-A-1", "Oficial", "LOCAL", _d(-30))
    user.add_events("1001", [
        {"boe_id": "BOE-A-2", "fecha": _d(-5), "tipos": ["examen"], "fecha_examen": _d(20),
         "examen_evidencia": "El ejercicio se celebrará…", "url": "https://boe/2"},
        {"boe_id": "BOE-A-3", "fecha": _d(-3), "tipos": ["correccion"], "fecha_examen": _d(20)},
        {"boe_id": "BOE-A-4", "fecha": _d(-60), "tipos": ["examen"], "fecha_examen": _d(-40)},
    ])
    eventos = agenda_mod.fechas(built_index, user, HOY, 25)
    resumen = [(e["fecha"], e["tipo"], e["referencia"]) for e in eventos]
    assert resumen == [
        (_d(2), "apertura", "1002"),
        (_d(5), "cierre", "1003"),
        (_d(6), "apertura", "1003"),
        (_d(10), "cierre", "1001"),
        (_d(20), "cierre", "1002"),
        (_d(20), "examen", "1001"),   # dos anuncios con la misma fecha: un solo evento
    ]
    examen = next(e for e in eventos if e["tipo"] == "examen")
    assert examen["evidencia"].startswith("El ejercicio") and examen["dias"] == 20


def test_a_ics_titulos_avisos_y_uid_estable(built_index, tmp_path):
    user = _user(tmp_path)
    user.add("1001")
    lista = agenda_mod.a_ics(agenda_mod.fechas(built_index, user, HOY, 30))
    assert lista[0].titulo.startswith("Cierra plazo: ")
    assert lista[0].aviso_dias == 3
    assert lista[0].uid == f"1001-cierre-{_d(10)}@oposiciones-cli"
    assert "Comprueba siempre la convocatoria oficial." in lista[0].descripcion


# --- comando agenda ----------------------------------------------------------------------------


def test_cli_agenda(built_index, tmp_path):
    _user(tmp_path).add("1001")
    result = _cli(built_index, tmp_path, "agenda", "--dias", "30")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert [(e["tipo"], e["referencia"]) for e in payload["eventos"]] == [("cierre", "1001")]

    tabla = _cli(built_index, tmp_path, "agenda", "--format", "table")
    assert "cierre" in tabla.stdout and "1001" in tabla.stdout and "dias" in tabla.stdout


def test_cli_agenda_ics_fichero_y_stdout(built_index, tmp_path):
    _user(tmp_path).add("1003")
    destino = tmp_path / "salida" / "opos.ics"
    result = _cli(built_index, tmp_path, "agenda", "--ics", str(destino))
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["ics"] == str(destino)
    contenido = destino.read_text(encoding="utf-8")
    assert contenido.count("BEGIN:VEVENT") == 3  # cierre del 1.er plazo; apertura y cierre del 2.º

    stdout = _cli(built_index, tmp_path, "agenda", "--ics", "-")
    assert stdout.exit_code == 0
    assert stdout.stdout.startswith("BEGIN:VCALENDAR")
    assert stdout.stdout == contenido.replace(
        contenido.split("DTSTAMP:")[1][:16], stdout.stdout.split("DTSTAMP:")[1][:16]
    )


def test_cli_agenda_vacia_avisa(built_index, tmp_path):
    result = _cli(built_index, tmp_path, "agenda")
    assert result.exit_code == 0
    assert "no tienes favoritos ni seguimientos" in result.stderr
    assert _cli(built_index, tmp_path, "agenda", "--dias", "-1").exit_code == 2


# --- comando panel -----------------------------------------------------------------------------


def test_cli_panel(built_index, tmp_path):
    user = _user(tmp_path)
    user.add("1001")
    user.follow("1001", "BOE-A-1", "Oficial", "LOCAL", _d(-30))
    user.set_reviewed("1001", _d(-2))
    user.add_events("1001", [{"boe_id": "BOE-A-9", "fecha": _d(-1), "tipos": ["aprobados"]},
                             {"boe_id": "BOE-A-8", "fecha": _d(-40), "tipos": ["admitidos"]}])
    result = _cli(built_index, tmp_path, "panel", "--dias", "14")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert [(e["tipo"], e["referencia"]) for e in payload["plazos"]] == [("cierre", "1001")]
    assert [e["boe_id"] for e in payload["novedades_seguimiento"]] == ["BOE-A-9"]
    assert payload["seguimientos"] == 1
    assert {c["referencia"] for c in payload["nuevas"]} == {"1001", "1003"}
    assert "sin revisar hoy" in result.stderr

    texto = _cli(built_index, tmp_path, "panel", "--format", "text").stdout
    for seccion in ("Plazos de tus favoritos:", "Próximos exámenes:", "Novedades de lo que sigues:",
                    "Nuevas convocatorias abiertas (7 días):"):
        assert seccion in texto
    assert "Cierra · " in texto and "aprobados" in texto


def test_cli_panel_guarda_y_olvida_filtros(built_index, tmp_path):
    guardado = _cli(built_index, tmp_path, "panel", "--grupo", "C2", "--guardar")
    assert guardado.exit_code == 0, guardado.output
    assert json.loads(guardado.stdout)["filtros"] == {"grupo": "C2"}
    otra_vez = json.loads(_cli(built_index, tmp_path, "panel").stdout)
    assert otra_vez["filtros"] == {"grupo": "C2"}
    assert {c["grupo_codigo"] for c in otra_vez["nuevas"]} <= {"C2"}
    # Un filtro dado en la orden manda sobre el guardado, sin cambiarlo.
    puntual = json.loads(_cli(built_index, tmp_path, "panel", "--grupo", "A1").stdout)
    assert puntual["filtros"] == {"grupo": "A1"}
    assert json.loads(_cli(built_index, tmp_path, "panel").stdout)["filtros"] == {"grupo": "C2"}
    olvidado = json.loads(_cli(built_index, tmp_path, "panel", "--olvidar").stdout)
    assert olvidado["filtros"] == {}


def test_cli_panel_no_guarda_un_nivel_invalido(built_index, tmp_path):
    result = _cli(built_index, tmp_path, "panel", "--mi-nivel", "carnet", "--guardar")
    assert result.exit_code == 2
    assert _user(tmp_path).preferences() == {}


@pytest.mark.parametrize("dias", ["0", "-3"])
def test_cli_panel_dias_invalidos(built_index, tmp_path, dias):
    assert _cli(built_index, tmp_path, "panel", "--dias", dias).exit_code == 2
