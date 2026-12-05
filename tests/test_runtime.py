from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from oposiciones.cache import Cache
from oposiciones.errors import OfflineError
from oposiciones.http import set_default_transport
from oposiciones.runtime import State, ensure_index

FIXTURES = Path(__file__).parent / "fixtures"


def test_ensure_index_downloads_and_reuses(tmp_path: Path):
    xml = (FIXTURES / "pag_sample.xml").read_bytes()
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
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
