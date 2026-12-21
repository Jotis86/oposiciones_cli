from __future__ import annotations

from datetime import timedelta

from oposiciones.db import Index, UserStore, refresh_states
from oposiciones.normalize import today


def test_rebuild_and_count(built_index: Index):
    assert built_index.count() == 4
    assert built_index.exists
    assert built_index.is_fresh(3600)


def test_get_and_get_by_boe(built_index: Index):
    record = built_index.get("1001")
    assert record is not None
    assert record["referencia"] == "1001"
    assert record["plazas"]["convocadas"] == 4
    assert record["plazos"]

    by_boe = built_index.get_by_boe("BOE-A-2026-25516")
    assert by_boe is not None
    assert by_boe["referencia"] == "1001"
    assert built_index.get("9999") is None


def test_search_filters(built_index: Index):
    rows, total = built_index.search(grupo="A1", tipo="convocatoria")
    assert total == 1
    assert rows[0]["referencia"] == "1002"

    rows, total = built_index.search(provincia="Madrid", tipo="convocatoria")
    assert total == 1
    assert rows[0]["referencia"] == "1003"

    rows, total = built_index.search(abiertas=True, tipo="convocatoria", sort="cierre")
    assert total == 2
    assert rows[0]["referencia"] == "1003"

    rows, total = built_index.search(texto="administrativo", tipo="convocatoria")
    assert total == 1
    assert rows[0]["referencia"] == "1003"

    rows, total = built_index.search(plazas_min=100, tipo="convocatoria")
    assert total == 1
    assert rows[0]["referencia"] == "1003"

    rows, total = built_index.search(tipo="bolsa")
    assert total == 1
    assert rows[0]["referencia"] == "1004"

    rows, total = built_index.search(organismo="Alicante", tipo="convocatoria")
    assert total == 1

    rows, total = built_index.search(ambito="LOCAL", tipo="convocatoria")
    assert total == 1


def test_plazos_and_calendar(built_index: Index):
    rows = built_index.plazos(dias=30, solo_abiertos=True, tipo="convocatoria")
    refs = {row["referencia"] for row in rows}
    assert refs == {"1001", "1003"}
    assert rows[0]["fin"] <= rows[-1]["fin"]

    upcoming = built_index.plazos(
        dias=30, solo_abiertos=False, incluir_proximos=True, tipo="convocatoria"
    )
    assert any(row["referencia"] == "1002" for row in upcoming)

    calendar = built_index.calendar(dias=30, tipo="convocatoria")
    assert {row["referencia"] for row in calendar} == {"1001", "1002", "1003"}


def test_stats(built_index: Index):
    result = built_index.stats(por="comunidad", tipo="convocatoria", top=10)
    assert result["totales"] == {"convocatorias": 3, "plazas": 289, "abiertas": 2}
    keys = {row["clave"] for row in result["filas"]}
    assert "MADRID, COMUNIDAD DE" in keys

    by_group = built_index.stats(por="grupo", tipo="convocatoria", top=10)
    assert by_group["filas"]


def test_audit(built_index: Index):
    audit = built_index.audit()
    assert "titulo" in audit
    assert audit["titulo"]["vacios"] == 0


def test_refresh_states():
    base = today()
    record = {
        "plazos": [
            {
                "inicio": (base - timedelta(days=1)).isoformat(),
                "fin": (base + timedelta(days=3)).isoformat(),
            }
        ]
    }
    result = refresh_states(record, base)
    assert result["estado"] == "abierto"
    assert result["dias_restantes"] == 3


def test_user_store(tmp_path):
    store = UserStore(tmp_path / "user.db")
    assert store.list() == []
    store.add("1001", "nota", "tag")
    favorites = store.list()
    assert favorites[0]["referencia"] == "1001"
    assert store.get("1001")["nota"] == "nota"

    store.save_analysis("1001", {"ok": True})
    assert store.get_analysis("1001") == {"ok": True}

    assert store.remove("1001") is True
    assert store.remove("1001") is False
    store.add("1001")
    store.add("1002")
    assert store.clear() == 2
