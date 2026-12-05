from __future__ import annotations

from pathlib import Path

from oposiciones.cache import Cache


def test_derived_and_entries(tmp_path: Path):
    cache = Cache(tmp_path)
    assert cache.get_derived("resumen", 60) is None
    cache.put_derived("resumen", {"a": 1}, {"url": "https://example.com"})
    data, meta = cache.get_derived("resumen", 60)
    assert data == {"a": 1}
    assert meta["url"] == "https://example.com"
    assert cache.entries()


def test_put_file_and_clear_all(tmp_path: Path):
    cache = Cache(tmp_path)
    source = tmp_path / "tmp.bin"
    source.write_bytes(b"contenido")
    key = cache.key("pag", "https://example.com")
    path = cache.put_file(key, source, {"source": "pag", "url": "https://example.com"})
    assert path.is_file()
    assert path.read_bytes() == b"contenido"
    assert cache.body_path(key) == path
    assert cache.clear() >= 1


def test_key_is_stable(tmp_path: Path):
    cache = Cache(tmp_path)
    first = cache.key("pag", "https://example.com", {"b": "2", "a": "1"})
    second = cache.key("pag", "https://example.com", {"a": "1", "b": "2"})
    assert first == second
