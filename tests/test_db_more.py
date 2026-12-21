from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from oposiciones.db import Index, UserStore, refresh_states
from oposiciones.normalize import today


def test_empty_index(tmp_path: Path):
    index = Index(tmp_path / "empty.db")
    assert index.exists is False
    assert index.count() == 0
    assert index.meta() == {}
    assert index.get("x") is None
    assert index.get_by_boe("x") is None
    assert index.search() == ([], 0)
    assert index.plazos() == []
    assert index.calendar() == []
    assert index.stats() == {"totales": {}, "filas": []}
    assert index.audit() == {}
    assert index.all_refs() == []


def test_corrupt_index(tmp_path: Path):
    path = tmp_path / "corrupt.db"
    path.write_text("no sqlite", encoding="utf-8")
    index = Index(path)
    assert index.meta() == {}
    assert index.count() == 0


def test_extra_filters(built_index: Index):
    rows, total = built_index.search(especialidad="oficial", tipo="convocatoria")
    assert total == 1

    rows, total = built_index.search(tipo_personal="funcionario", tipo="convocatoria")
    assert total == 2

    rows, total = built_index.search(via="ingreso libre", tipo="convocatoria")
    assert total == 2

    rows, total = built_index.search(plazas_max=10, tipo="convocatoria")
    assert total == 1

    rows, total = built_index.search(texto="no existe", tipo="convocatoria")
    assert total == 0

    rows, total = built_index.search(
        desde=today().isoformat(), hasta=today().isoformat(), tipo="todas"
    )
    assert total == 4


def test_stats_other_dimensions(built_index: Index):
    by_month = built_index.stats(por="mes", tipo="convocatoria", top=5)
    assert by_month["filas"]
    by_via = built_index.stats(por="via", tipo="convocatoria", top=5)
    assert by_via["filas"]
    by_type = built_index.stats(por="tipo", tipo="todas", top=5)
    assert by_type["totales"]["convocatorias"] == 4


def test_plazos_filters(built_index: Index):
    rows = built_index.plazos(
        dias=30, solo_abiertos=True, comunidad="Madrid", tipo="convocatoria"
    )
    assert {row["referencia"] for row in rows} == {"1003"}

    rows = built_index.plazos(
        dias=30, solo_abiertos=True, grupo="C2", tipo="convocatoria"
    )
    assert {row["referencia"] for row in rows} == {"1001"}


def test_refresh_states_edges():
    base = today()
    no_plazos = refresh_states({"plazos": []}, base)
    assert no_plazos["estado"] == "desconocido"
    assert no_plazos["cierre"] is None

    closed = {
        "plazos": [
            {
                "inicio": (base - timedelta(days=20)).isoformat(),
                "fin": (base - timedelta(days=10)).isoformat(),
            }
        ]
    }
    result = refresh_states(closed, base)
    assert result["estado"] == "cerrado"
    assert result["dias_restantes"] == -10


def test_user_store_missing(tmp_path: Path):
    store = UserStore(tmp_path / "user.db")
    assert store.get("nope") is None
    assert store.get_analysis("nope") is None
