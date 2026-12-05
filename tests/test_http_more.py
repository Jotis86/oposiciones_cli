from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from oposiciones.cache import Cache
from oposiciones.errors import ApiChangedError, BlockedError, UpstreamError
from oposiciones.http import Fetched, Fetcher, set_default_transport


@pytest.fixture(autouse=True)
def reset_transport():
    yield
    set_default_transport(None)


def make_fetcher(tmp_path: Path, handler) -> Fetcher:
    set_default_transport(httpx.MockTransport(handler))
    return Fetcher(Cache(tmp_path), pacing=0)


def test_blocked_and_not_found(tmp_path: Path):
    def blocked(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, content=b"no")

    fetcher = make_fetcher(tmp_path, blocked)
    try:
        with pytest.raises(BlockedError):
            fetcher.get("https://example.com/blocked", source="test", ttl=60, retries=0)
    finally:
        fetcher.close()

    def missing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, content=b"no")

    fetcher = make_fetcher(tmp_path, missing)
    try:
        with pytest.raises(ApiChangedError):
            fetcher.get("https://example.com/missing", source="test", ttl=60, retries=0)
    finally:
        fetcher.close()


def test_server_error_and_empty(tmp_path: Path):
    def boom(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"boom")

    fetcher = make_fetcher(tmp_path, boom)
    try:
        with pytest.raises(UpstreamError):
            fetcher.get("https://example.com/boom", source="test", ttl=60, retries=0)
    finally:
        fetcher.close()

    def empty(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"")

    fetcher = make_fetcher(tmp_path, empty)
    try:
        with pytest.raises(BlockedError):
            fetcher.get("https://example.com/empty", source="test", ttl=60, retries=0)
    finally:
        fetcher.close()


def test_offline_uses_stale_cache(tmp_path: Path):
    cache = Cache(tmp_path)
    key = cache.key("test", "https://example.com/cached")
    cache.put(key, b"cached", {"source": "test", "url": "https://example.com/cached"})
    fetcher = Fetcher(cache, offline=True, pacing=0)
    try:
        fetched = fetcher.get("https://example.com/cached", source="test", ttl=0)
        assert fetched.body == b"cached"
        assert fetched.cached is True
    finally:
        fetcher.close()


def test_download_binary(tmp_path: Path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"%PDF-1.4 fake")

    set_default_transport(httpx.MockTransport(handler))
    fetcher = Fetcher(Cache(tmp_path / "cache"), pacing=0)
    destination = tmp_path / "doc.pdf"
    try:
        size = fetcher.download_binary("https://example.com/doc.pdf", destination)
        assert size > 0
        assert destination.read_bytes().startswith(b"%PDF")
    finally:
        fetcher.close()


def test_fetched_ref():
    fetched = Fetched(
        source="test",
        url="https://example.com",
        body=b"",
        meta={"fetched_at": "2026-12-04T00:00:00"},
        cached=True,
        stale=True,
        age_seconds=100,
        content_type="text/plain",
    )
    ref = fetched.ref("Prueba")
    assert ref["name"] == "Prueba"
    assert ref["stale"] is True
