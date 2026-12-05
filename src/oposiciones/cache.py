"""Caché en disco para las fuentes públicas.

Cada entrada guarda el cuerpo y un JSON con metadatos. Las escrituras son atómicas y se
serializan con un lock, de modo que dos comandos simultáneos no dejan ficheros a medias.
"""

from __future__ import annotations

import fcntl
import gzip
import hashlib
import json
import os
import re
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SAFE = re.compile(r"[^a-z0-9_.-]+")


@dataclass
class CacheEntry:
    body: bytes
    meta: dict[str, Any]
    age_seconds: float
    fresh: bool


def _safe(value: str) -> str:
    return _SAFE.sub("-", value.casefold()).strip("-") or "data"


class Cache:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock_path = self.root / ".lock"

    # ------------------------------------------------------------------ keys

    def key(self, source: str, url: str, params: dict[str, Any] | None = None) -> str:
        payload = url
        if params:
            payload += "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return f"{_safe(source)}/{digest}"

    def _paths(self, key: str) -> tuple[Path, Path]:
        base = self.root / key
        return base.with_suffix(".body"), base.with_suffix(".meta.json")

    def body_path(self, key: str) -> Path:
        return self._paths(key)[0]

    # ------------------------------------------------------------------ io

    @contextmanager
    def _locked(self) -> Iterator[None]:
        with self.lock_path.open("a+b") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _atomic_write(self, path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=path.suffix)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def get(self, key: str, ttl: float, *, allow_stale: bool = False) -> CacheEntry | None:
        body_path, meta_path = self._paths(key)
        if not body_path.is_file() or not meta_path.is_file():
            return None
        try:
            meta = json.loads(meta_path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        fetched = meta.get("fetched_ts")
        if not isinstance(fetched, (int, float)):
            return None
        age = max(0.0, time.time() - float(fetched))
        fresh = age <= ttl
        if not fresh and not allow_stale:
            return None
        try:
            stored = body_path.read_bytes()
            body = gzip.decompress(stored) if meta.get("compressed") else stored
        except (OSError, EOFError):
            return None
        return CacheEntry(body=body, meta=meta, age_seconds=age, fresh=fresh)

    def put(self, key: str, body: bytes, meta: dict[str, Any]) -> None:
        body_path, meta_path = self._paths(key)
        entry_meta = dict(meta)
        entry_meta.setdefault("fetched_ts", time.time())
        compressed = len(body) > 256 * 1024
        stored = gzip.compress(body, compresslevel=6) if compressed else body
        entry_meta["compressed"] = compressed
        entry_meta["original_size"] = len(body)
        entry_meta["size"] = len(stored)
        with self._locked():
            self._atomic_write(body_path, stored)
            self._atomic_write(
                meta_path, json.dumps(entry_meta, ensure_ascii=False).encode("utf-8")
            )

    def put_file(self, key: str, source_path: Path, meta: dict[str, Any]) -> Path:
        """Mueve un fichero ya descargado a la caché y escribe sus metadatos."""
        body_path, meta_path = self._paths(key)
        entry_meta = dict(meta)
        entry_meta.setdefault("fetched_ts", time.time())
        entry_meta["size"] = source_path.stat().st_size
        with self._locked():
            body_path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source_path, body_path)
            self._atomic_write(
                meta_path, json.dumps(entry_meta, ensure_ascii=False).encode("utf-8")
            )
        return body_path

    # ------------------------------------------------------------------ derived

    def derived_path(self, name: str) -> Path:
        return self.root / "derived" / f"{_safe(name)}.json.gz"

    def get_derived(self, name: str, ttl: float) -> tuple[Any, dict[str, Any]] | None:
        path = self.derived_path(name)
        if not path.is_file():
            return None
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, ValueError):
            return None
        meta = payload.get("_meta") if isinstance(payload, dict) else None
        if not isinstance(meta, dict):
            return None
        fetched = meta.get("fetched_ts")
        if not isinstance(fetched, (int, float)) or time.time() - float(fetched) > ttl:
            return None
        return payload.get("data"), meta

    def put_derived(self, name: str, data: Any, meta: dict[str, Any]) -> None:
        payload = {"_meta": {**meta, "fetched_ts": time.time()}, "data": data}
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        path = self.derived_path(name)
        with self._locked():
            self._atomic_write(path, gzip.compress(raw, compresslevel=6))

    # ------------------------------------------------------------------ admin

    def entries(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for meta_path in sorted(self.root.glob("*/*.meta.json")):
            try:
                meta = json.loads(meta_path.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            fetched = meta.get("fetched_ts")
            url = meta.get("url")
            if isinstance(url, str) and "?" in url:
                url = url.split("?", 1)[0] + "?…"
            rows.append(
                {
                    "source": meta_path.parent.name,
                    "url": url,
                    "fetched_at": meta.get("fetched_at"),
                    "age_seconds": round(time.time() - float(fetched), 1)
                    if isinstance(fetched, (int, float))
                    else None,
                    "size": meta.get("size"),
                }
            )
        for derived in sorted(self.root.glob("derived/*.json.gz")):
            try:
                with gzip.open(derived, "rt", encoding="utf-8") as handle:
                    meta = json.load(handle).get("_meta", {})
            except (OSError, ValueError):
                continue
            fetched = meta.get("fetched_ts")
            rows.append(
                {
                    "source": f"derived/{derived.stem.removesuffix('.json')}",
                    "url": meta.get("url"),
                    "fetched_at": meta.get("fetched_at"),
                    "age_seconds": round(time.time() - float(fetched), 1)
                    if isinstance(fetched, (int, float))
                    else None,
                    "size": derived.stat().st_size,
                }
            )
        return rows

    def clear(self, source: str | None = None) -> int:
        removed = 0
        if source:
            base = self.root / _safe(source)
            targets = [base] if base.exists() else []
            derived = self.root / "derived" / f"{_safe(source)}.json.gz"
            if derived.exists():
                targets.append(derived)
        else:
            targets = [p for p in self.root.iterdir() if p.name != ".lock"]
        with self._locked():
            for target in targets:
                if target.is_dir():
                    for child in sorted(target.rglob("*"), reverse=True):
                        if child.is_file():
                            child.unlink(missing_ok=True)
                            removed += 1
                        elif child.is_dir():
                            child.rmdir()
                    target.rmdir()
                elif target.is_file():
                    target.unlink(missing_ok=True)
                    removed += 1
        return removed
