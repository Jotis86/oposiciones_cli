from __future__ import annotations

import sqlite3
from pathlib import Path

import httpx
import pytest

from oposiciones.cache import Cache
from oposiciones.errors import OfflineError, UpstreamError
from oposiciones.http import set_default_transport
from oposiciones.runtime import State, ensure_index


@pytest.fixture(autouse=True)
def reset_transport():
    yield
    set_default_transport(None)


def test_offline_with_index(built_index, tmp_path: Path):
    state = State(
        cache=Cache(built_index.path.parent),
        data_dir=tmp_path / "data",
        offline=True,
    )
    assert ensure_index(state).count() == 4


def test_indice_caducado_no_se_actualiza_solo(built_index, tmp_path: Path):
    with sqlite3.connect(built_index.path) as conn:
        conn.execute("UPDATE meta SET value = '0' WHERE key = 'last_sync_ts'")
        conn.commit()

    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500, content=b"boom")

    set_default_transport(httpx.MockTransport(handler))
    state = State(cache=Cache(built_index.path.parent), data_dir=tmp_path / "data")
    index = ensure_index(state)
    assert index.count() == 4
    assert calls["n"] == 0
    assert any("actualizar" in warning for warning in state.warnings)


def test_refresh_without_index_fails(tmp_path: Path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"boom")

    set_default_transport(httpx.MockTransport(handler))
    state = State(
        cache=Cache(tmp_path / "cache"),
        data_dir=tmp_path / "data",
        refresh=True,
    )
    with pytest.raises(UpstreamError):
        ensure_index(state)


def test_offline_without_index(tmp_path: Path):
    state = State(
        cache=Cache(tmp_path / "cache"),
        data_dir=tmp_path / "data",
        offline=True,
    )
    with pytest.raises(OfflineError):
        ensure_index(state)
