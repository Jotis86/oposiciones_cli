from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from oposiciones.cache import Cache
from oposiciones.errors import OfflineError
from oposiciones.http import Fetcher, set_default_transport


@pytest.fixture(autouse=True)
def reset_transport():
    yield
    set_default_transport(None)


def test_cache_roundtrip(tmp_path: Path):
    cache = Cache(tmp_path)
    key = cache.key("test", "https://example.com", {"a": "1"})
    cache.put(key, b"x" * 300_000, {"source": "test", "url": "https://example.com"})
    entry = cache.get(key, 60)
    assert entry is not None
    assert entry.body == b"x" * 300_000
    assert entry.meta["compressed"] is True
    assert cache.entries()
    assert cache.clear("test") == 2
    assert cache.get(key, 60) is None


def test_fetcher_get_and_post(tmp_path: Path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if request.method == "POST":
            return httpx.Response(200, content=b"posted", headers={"content-type": "text/plain"})
        return httpx.Response(200, content=b"hello", headers={"content-type": "text/plain"})

    set_default_transport(httpx.MockTransport(handler))
    cache = Cache(tmp_path)
    fetcher = Fetcher(cache, pacing=0)
    try:
        first = fetcher.get("https://example.com/data", source="test", ttl=60)
        assert first.body == b"hello"
        assert first.cached is False
        second = fetcher.get("https://example.com/data", source="test", ttl=60)
        assert second.cached is True
        assert calls["n"] == 1

        posted = fetcher.post(
            "https://example.com/export",
            source="pag",
            ttl=60,
            data={"a": "1"},
        )
        assert posted.body == b"posted"
        assert calls["n"] == 2
    finally:
        fetcher.close()


def test_fetcher_offline_without_cache(tmp_path: Path):
    cache = Cache(tmp_path)
    fetcher = Fetcher(cache, offline=True, pacing=0)
    try:
        with pytest.raises(OfflineError):
            fetcher.get("https://example.com/none", source="test", ttl=60)
    finally:
        fetcher.close()


def test_fetcher_stale_fallback(tmp_path: Path):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, content=b"old", headers={"content-type": "text/plain"})
        return httpx.Response(500, content=b"boom")

    set_default_transport(httpx.MockTransport(handler))
    cache = Cache(tmp_path)
    fetcher = Fetcher(cache, pacing=0)
    try:
        fetcher.get("https://example.com/stale", source="test", ttl=0, retries=0)
        stale = fetcher.get("https://example.com/stale", source="test", ttl=0, retries=0)
        assert stale.stale is True
        assert stale.body == b"old"
    finally:
        fetcher.close()
