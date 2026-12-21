from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from oposiciones import config
from oposiciones.db import Index, UserStore, refresh_states
from oposiciones.normalize import today
from oposiciones.providers import pag

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_xml() -> bytes:
    return (FIXTURES / "pag_sample.xml").read_bytes()


@pytest.fixture
def sample_records(sample_xml: bytes) -> list[dict]:
    return pag.parse(sample_xml, base=date(2026, 12, 4))


@pytest.fixture
def records_today(sample_records: list[dict]) -> list[dict]:
    base = today()

    def set_plazo(record: dict, start: int, end: int, second: tuple[int, int] | None = None):
        plazos = [
            {
                "plazo_id": f"{record['referencia']}-a",
                "inicio": (base + timedelta(days=start)).isoformat(),
                "fin": (base + timedelta(days=end)).isoformat(),
            }
        ]
        if second:
            plazos.append(
                {
                    "plazo_id": f"{record['referencia']}-b",
                    "inicio": (base + timedelta(days=second[0])).isoformat(),
                    "fin": (base + timedelta(days=second[1])).isoformat(),
                }
            )
        record["plazos"] = plazos
        return record

    by_ref = {record["referencia"]: record for record in sample_records}
    set_plazo(by_ref["1001"], -1, 10)
    set_plazo(by_ref["1002"], 2, 20)
    set_plazo(by_ref["1003"], -10, 5, second=(6, 30))
    set_plazo(by_ref["1004"], -3, 27)
    for record in sample_records:
        record["fecha_publicacion"] = base.isoformat()
        refresh_states(record, base)
    return sample_records


@pytest.fixture
def built_index(tmp_path: Path, records_today: list[dict]) -> Index:
    index = Index(tmp_path / "index.db")
    index.rebuild(records_today, {"name": "test", "cached": False})
    return index


@pytest.fixture
def user_store(tmp_path: Path) -> UserStore:
    return UserStore(tmp_path / "user.db")


@pytest.fixture(autouse=True)
def sin_ritmo_de_peticiones(monkeypatch):
    """En los tests no hay red real: el ritmo entre peticiones solo los ralentiza."""
    monkeypatch.setattr(config, "PACING_SECONDS", 0)
