"""Comprobaciones live, solo con OPOSICIONES_LIVE=1 pytest -m live."""

from __future__ import annotations

import os

import pytest

from oposiciones.cache import Cache
from oposiciones.http import Fetcher
from oposiciones.normalize import today
from oposiciones.providers import boe, pag

pytestmark = pytest.mark.live


@pytest.mark.skipif(
    os.environ.get("OPOSICIONES_LIVE") != "1", reason="live tests desactivados"
)
def test_pag_export(tmp_path):
    fetcher = Fetcher(Cache(tmp_path), pacing=0)
    try:
        fetched = pag.fetch(fetcher)
        records = pag.parse(fetched.body)
        assert len(records) > 100
        assert all(record["referencia"] for record in records[:10])
    finally:
        fetcher.close()


@pytest.mark.skipif(
    os.environ.get("OPOSICIONES_LIVE") != "1", reason="live tests desactivados"
)
def test_boe_sumario(tmp_path):
    fetcher = Fetcher(Cache(tmp_path), pacing=0)
    try:
        fetched = boe.fetch_sumario(fetcher, today())
        payload = boe.parse_sumario(fetched.body)
        assert payload["status"]["code"] == "200"
        assert isinstance(boe.items(payload), list)
    finally:
        fetcher.close()
