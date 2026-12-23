"""Estados recalculados al leer, orden por cierre, regla única de "abierto", grupo B y zona
horaria. Cada test reproduce un fallo concreto que existía antes."""

from __future__ import annotations

import copy
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from typer.testing import CliRunner

from oposiciones import normalize
from oposiciones.cli import app
from oposiciones.db import Index, grupo_filtro, grupos_filtro, refresh_states

HOY = date(2026, 12, 5)


def _d(days: int) -> str:
    return (HOY + timedelta(days=days)).isoformat()


def _record(base: dict, ref: str, plazos: list[tuple[str | None, str | None]], **extra) -> dict:
    record = copy.deepcopy(base)
    record["referencia"] = ref
    record["boe_id"] = None
    record["tipo"] = "CONVOCATORIA"
    record["fecha_publicacion"] = _d(-30)
    record["plazos"] = [
        {"plazo_id": f"{ref}-{i}", "inicio": inicio, "fin": fin}
        for i, (inicio, fin) in enumerate(plazos)
    ]
    record.update(extra)
    return record


def _build(tmp_path: Path, records: list[dict], built_on: date) -> Index:
    """Construye el índice con los estados calculados en ``built_on`` (como si fuera viejo)."""
    for record in records:
        refresh_states(record, built_on)
    index = Index(tmp_path / "index.db")
    index.rebuild(records, {"name": "test", "cached": False})
    return index


# --- 1. estado, cierre y días restantes se recalculan al leer ----------------------------------


def test_search_recalcula_estado_guardado(tmp_path, sample_records):
    # Construido hace 5 días: entonces estaba abierta con 3 días restantes.
    records = [_record(sample_records[0], "A", [(_d(-30), _d(-2))])]
    index = _build(tmp_path, records, HOY - timedelta(days=5))

    found, _ = index.search(base=HOY, tipo="todas", include_future=True)
    assert found[0]["estado"] == "cerrado"
    assert found[0]["dias_restantes"] == -2


def test_search_recalcula_cierre_si_hay_un_plazo_posterior(tmp_path, sample_records):
    records = [_record(sample_records[0], "A", [(_d(-30), _d(-1)), (_d(10), _d(40))])]
    index = _build(tmp_path, records, HOY - timedelta(days=5))

    found, _ = index.search(base=HOY, tipo="todas")
    assert found[0]["cierre"] == _d(40)
    assert found[0]["dias_restantes"] == 40
    assert found[0]["estado"] == "proximo"


def test_get_recalcula_estado(tmp_path, sample_records):
    records = [_record(sample_records[0], "A", [(_d(-30), _d(-2))])]
    index = _build(tmp_path, records, HOY - timedelta(days=5))
    # get() usa la fecha real de hoy; el plazo está cerrado en cualquier caso.
    assert index.get("A")["estado"] == "cerrado"


def test_plazos_y_calendario_recalculan_dias(tmp_path, sample_records):
    records = [_record(sample_records[0], "A", [(_d(-30), _d(3))])]
    index = _build(tmp_path, records, HOY - timedelta(days=5))

    rows = index.plazos(dias=30, base=HOY)
    assert rows[0]["dias_restantes"] == 3
    assert rows[0]["estado"] == "abierto"
    events = index.calendar(dias=30, base=HOY)
    assert events[0]["dias_restantes"] == 3


def test_cli_buscar_no_muestra_abierto_lo_cerrado(tmp_path, sample_records):
    real_today = normalize.today()
    records = [
        _record(sample_records[0], "A", [((real_today - timedelta(days=30)).isoformat(),
                                          (real_today - timedelta(days=1)).isoformat())])
    ]
    index = _build(tmp_path, records, real_today - timedelta(days=3))
    assert index.search(base=real_today - timedelta(days=3))[0][0]["estado"] == "abierto"

    result = CliRunner().invoke(
        app,
        ["--cache-dir", str(tmp_path), "--data-dir", str(tmp_path / "data"), "--offline",
         "buscar", "--sort", "fecha", "--historico"],
    )
    assert result.exit_code == 0, result.output
    item = json.loads(result.stdout)["convocatorias"][0]
    assert item["estado"] == "cerrado"
    assert item["dias_restantes"] == -1


# --- 2. --sort cierre ------------------------------------------------------------------------


def test_sort_cierre_pone_primero_los_proximos_cierres(tmp_path, sample_records):
    base = sample_records[0]
    records = [
        _record(base, "cerrada-antigua", [(_d(-130), _d(-100))]),
        _record(base, "cerrada-reciente", [(_d(-30), _d(-1))]),
        _record(base, "abierta-20", [(_d(-5), _d(20))]),
        _record(base, "abierta-3", [(_d(-5), _d(3))]),
        _record(base, "sin-plazos", []),
        # Cierre guardado ya pasado, pero tiene un segundo plazo en 40 días.
        _record(base, "segundo-plazo", [(_d(-30), _d(-2)), (_d(10), _d(40))]),
    ]
    index = _build(tmp_path, records, HOY - timedelta(days=5))

    found, _ = index.search(base=HOY, sort="cierre", tipo="todas", limit=10)
    assert [r["referencia"] for r in found] == [
        "abierta-3",
        "abierta-20",
        "segundo-plazo",
        "cerrada-reciente",
        "cerrada-antigua",
        "sin-plazos",
    ]


# --- 6. regla única de "abierto" ---------------------------------------------------------------


def test_plazo_sin_inicio_es_abierto_en_todas_partes(tmp_path, sample_records):
    records = [_record(sample_records[0], "sin-inicio", [(None, _d(10))])]
    index = _build(tmp_path, records, HOY)

    found, total = index.search(base=HOY, abiertas=True, tipo="todas")
    assert total == 1
    assert found[0]["estado"] == "abierto"
    assert [r["referencia"] for r in index.plazos(dias=30, base=HOY)] == ["sin-inicio"]
    assert index.stats(base=HOY, tipo="todas")["totales"]["abiertas"] == 1


def test_plazo_futuro_no_es_abierto(tmp_path, sample_records):
    records = [_record(sample_records[0], "futuro", [(_d(2), _d(20))])]
    index = _build(tmp_path, records, HOY)

    assert index.search(base=HOY, abiertas=True, tipo="todas")[1] == 0
    assert index.plazos(dias=30, base=HOY) == []
    assert [r["referencia"] for r in index.plazos(
        dias=30, solo_abiertos=False, incluir_proximos=True, base=HOY
    )] == ["futuro"]


# --- 5. grupo B --------------------------------------------------------------------------------


def test_grupo_filtro_avisa_de_b():
    assert grupo_filtro("b") == ("C1", grupo_filtro("B")[1])
    assert "no distingue el grupo B" in (grupo_filtro("B")[1] or "")
    assert grupo_filtro("a1") == ("A1", None)
    assert grupo_filtro(None) == (None, None)
    # El BOE sí distingue B: se busca además de C1.
    assert grupos_filtro("b") == ["C1", "B"]
    assert grupos_filtro("a1") == ["A1"]


def test_cli_grupo_b_avisa_por_stderr(built_index, tmp_path):
    result = CliRunner().invoke(
        app,
        ["--cache-dir", str(built_index.path.parent), "--data-dir", str(tmp_path / "data"),
         "buscar", "--grupo", "B"],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert {item["grupo_codigo"] for item in payload["convocatorias"]} == {"C1"}
    assert "no distingue el grupo B" in result.stderr


def test_cli_grupo_c1_no_avisa(built_index, tmp_path):
    result = CliRunner().invoke(
        app,
        ["--cache-dir", str(built_index.path.parent), "--data-dir", str(tmp_path / "data"),
         "plazos", "--grupo", "C1"],
    )
    assert result.exit_code == 0, result.output
    assert "grupo" not in result.stderr


# --- 7. zona horaria ---------------------------------------------------------------------------


def test_today_usa_hora_de_madrid(monkeypatch):
    # 23:30 UTC del 31 de diciembre ya es 1 de enero en Madrid.
    instant = datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc)

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(normalize, "datetime", FakeDatetime)
    assert normalize.today() == date(2027, 1, 1)
