"""Cliente HTTP con caché, pacing y reintentos limitados.

Las fuentes son públicas. Se manda gzip, un User-Agent honesto y como máximo un reintento en
errores transitorios. Nunca se reintenta un 4xx.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from . import config
from .cache import Cache
from .errors import (
    ApiChangedError,
    BlockedError,
    NotFoundError,
    OfflineError,
    UpstreamError,
    UsageError,
)

_DEFAULT_TRANSPORT: httpx.BaseTransport | None = None
_PACE_LOCK = threading.Lock()
_LAST_REQUEST = 0.0


def set_default_transport(transport: httpx.BaseTransport | None) -> None:
    """Hook para tests: sustituye la red por un httpx.MockTransport."""
    global _DEFAULT_TRANSPORT
    _DEFAULT_TRANSPORT = transport


def _pace(seconds: float) -> None:
    if seconds <= 0:
        return
    global _LAST_REQUEST
    with _PACE_LOCK:
        elapsed = time.monotonic() - _LAST_REQUEST
        if elapsed < seconds:
            time.sleep(seconds - elapsed)
        _LAST_REQUEST = time.monotonic()


def _iso_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


Validator = Callable[[bytes], Any]

MAX_PDF_BYTES = 50 * 1024 * 1024


def _check_status(source: str, status: int, *, not_found_is_api_change: bool = True) -> None:
    """Traduce el código HTTP a los errores tipados del CLI."""
    if status in (403, 429):
        raise BlockedError(http_status=status, extra={"source": source})
    if status >= 500:
        raise UpstreamError(f"{source} devolvió HTTP {status}", http_status=status)
    if status == 404:
        if not_found_is_api_change:
            raise ApiChangedError(
                f"{source} devolvió 404; el endpoint puede haber cambiado",
                http_status=status,
            )
        raise NotFoundError(f"{source} devolvió 404: el documento no existe", http_status=status)
    if status >= 400:
        raise UpstreamError(f"{source} devolvió HTTP {status}", http_status=status)


@dataclass
class Fetched:
    source: str
    url: str
    body: bytes
    meta: dict[str, Any]
    cached: bool
    stale: bool
    age_seconds: float
    content_type: str | None
    parsed: Any = None

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")

    def ref(self, name: str | None = None) -> dict[str, Any]:
        ref: dict[str, Any] = {
            "name": name or self.source,
            "url": self.url,
            "fetched_at": self.meta.get("fetched_at"),
            "cached": self.cached,
        }
        if self.stale:
            ref["stale"] = True
            ref["age_seconds"] = round(self.age_seconds, 1)
        return ref


class Fetcher:
    def __init__(
        self,
        cache: Cache,
        *,
        refresh: bool = False,
        offline: bool = False,
        timeout: float | None = None,
        pacing: float | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.cache = cache
        self.refresh = refresh
        self.offline = offline
        self.timeout = config.TIMEOUT_SECONDS if timeout is None else timeout
        self.pacing = config.PACING_SECONDS if pacing is None else pacing
        self._transport = transport if transport is not None else _DEFAULT_TRANSPORT
        self._http = httpx.Client(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=True,
            transport=self._transport,
            headers={
                "User-Agent": config.USER_AGENT,
                "Accept": "application/json, application/xml, text/xml;q=0.9, "
                "text/html;q=0.8, */*;q=0.7",
                "Accept-Language": "es-ES,es;q=0.9",
                "Accept-Encoding": "gzip, deflate",
            },
        )

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------ helpers

    def _key(self, source: str, url: str, params: dict[str, Any] | None) -> str:
        return self.cache.key(source, url, params)

    def _cached(
        self, key: str, ttl: float, *, allow_stale_in_offline: bool = True
    ) -> Fetched | None:
        entry = self.cache.get(key, ttl, allow_stale=self.offline and allow_stale_in_offline)
        if entry is None:
            return None
        meta = entry.meta
        return Fetched(
            source=str(meta.get("source") or ""),
            url=str(meta.get("url") or ""),
            body=entry.body,
            meta=meta,
            cached=True,
            stale=not entry.fresh,
            age_seconds=entry.age_seconds,
            content_type=meta.get("content_type"),
        )

    def _validated(
        self, fetched: Fetched, validate: Validator | None
    ) -> Fetched | None:
        """Aplica ``validate`` a un cuerpo de la caché; si no es válido, lo ignora."""
        if validate is None:
            return fetched
        try:
            fetched.parsed = validate(fetched.body)
        except ApiChangedError:
            return None
        return fetched

    def recordar_ausente(self, url: str, *, source: str, cuerpo: bytes) -> None:
        """Guarda que ``url`` no existe (404), para no volver a pedirla. ``cuerpo`` es la marca que
        verá ``validate`` la próxima vez. Solo para direcciones que ya no van a aparecer."""
        self.cache.put(self._key(source, url, None), cuerpo, {
            "source": source, "url": url, "method": "GET", "fetched_at": _iso_now(),
            "content_type": None,
        })

    def _request(
        self,
        method: str,
        url: str,
        *,
        source: str,
        ttl: float,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        timeout: float | None = None,
        retries: int = 1,
        validate: Validator | None = None,
    ) -> Fetched:
        """Petición con caché.

        ``validate`` recibe el cuerpo y devuelve su versión interpretada (queda en
        ``Fetched.parsed``) o lanza ``ApiChangedError``. Una respuesta que no pasa la
        validación no se guarda en caché, así que nunca sustituye a la última copia válida.
        """
        cache_params = dict(params or {})
        if data:
            cache_params["__form__"] = "&".join(f"{k}={v}" for k, v in sorted(data.items()))
        key = self._key(source, url, cache_params or None)

        if not self.refresh and not self.offline:
            cached = self._cached(key, ttl)
            if cached is not None:
                cached.source = source
                valid = self._validated(cached, validate)
                if valid is not None:
                    return valid
        if self.offline:
            cached = self._cached(key, ttl, allow_stale_in_offline=True)
            if cached is None:
                raise OfflineError(
                    f"modo offline: no hay copia de {source} en cache", extra={"source": source}
                )
            cached.source = source
            if validate is not None:
                cached.parsed = validate(cached.body)
            return cached

        query = f"?{urlencode(params, doseq=True)}" if params else ""
        full_url = url + query
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                _pace(self.pacing)
                if method == "POST":
                    response = self._http.post(full_url, data=data, timeout=timeout or self.timeout)
                else:
                    response = self._http.get(full_url, timeout=timeout or self.timeout)
                body = response.content
                _check_status(source, response.status_code)
                if not body:
                    raise BlockedError(
                        f"{source} devolvió una respuesta vacía (posible bloqueo)",
                        http_status=response.status_code,
                    )
                parsed = validate(body) if validate is not None else None
                meta = {
                    "source": source,
                    "url": full_url,
                    "method": method,
                    "fetched_at": _iso_now(),
                    "content_type": response.headers.get("content-type"),
                }
                self.cache.put(key, body, meta)
                return Fetched(
                    source=source,
                    url=full_url,
                    body=body,
                    meta=meta,
                    cached=False,
                    stale=False,
                    age_seconds=0.0,
                    content_type=meta["content_type"],
                    parsed=parsed,
                )
            except (httpx.TimeoutException, UpstreamError, BlockedError) as exc:
                last_error = exc
                if attempt < retries and not isinstance(exc, BlockedError):
                    time.sleep(1.0 + attempt)
                    continue
                break
            except ApiChangedError as exc:
                # Formato inesperado o 404: reintentar no lo arregla.
                last_error = exc
                break
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < retries:
                    time.sleep(1.0 + attempt)
                    continue

        stale = self.cache.get(key, ttl, allow_stale=True)
        if stale is not None and stale.age_seconds <= max(ttl * 20, 3600):
            meta = stale.meta
            fetched = self._validated(
                Fetched(
                    source=source,
                    url=str(meta.get("url") or full_url),
                    body=stale.body,
                    meta=meta,
                    cached=True,
                    stale=True,
                    age_seconds=stale.age_seconds,
                    content_type=meta.get("content_type"),
                ),
                validate,
            )
            if fetched is not None:
                return fetched
        if isinstance(last_error, (UpstreamError, BlockedError, ApiChangedError)):
            raise last_error
        raise UpstreamError(
            f"no se pudo conectar con {source}", extra={"source": source}
        ) from last_error

    def get(
        self,
        url: str,
        *,
        source: str,
        ttl: float,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
        retries: int = 1,
        validate: Validator | None = None,
    ) -> Fetched:
        return self._request(
            "GET",
            url,
            source=source,
            ttl=ttl,
            params=params,
            timeout=timeout,
            retries=retries,
            validate=validate,
        )

    def post(
        self,
        url: str,
        *,
        source: str,
        ttl: float,
        data: dict[str, Any] | None = None,
        timeout: float | None = None,
        retries: int = 1,
        validate: Validator | None = None,
    ) -> Fetched:
        return self._request(
            "POST",
            url,
            source=source,
            ttl=ttl,
            data=data,
            timeout=timeout,
            retries=retries,
            validate=validate,
        )

    def download_binary(
        self,
        url: str,
        destination: Path,
        *,
        timeout: float | None = None,
        ttl: float | None = None,
        max_bytes: int = MAX_PDF_BYTES,
    ) -> int:
        """Descarga un PDF a ``destination`` y lo reutiliza mientras no caduque.

        Devuelve el tamaño en bytes del fichero local.

        - Con ``--offline`` no hace red: usa la copia local aunque esté caducada.
        - Comprueba que el contenido empieza por ``%PDF`` y no supera ``max_bytes``; si no,
          no se guarda nada.
        - Los errores de red se traducen a los errores tipados del CLI.
        """
        ttl = config.TTL_PDF if ttl is None else ttl
        if destination.is_file():
            fresh = (time.time() - destination.stat().st_mtime) <= ttl
            if self.offline or (fresh and not self.refresh):
                return destination.stat().st_size
        if self.offline:
            raise OfflineError(
                "modo offline: el PDF no está en la caché local", extra={"url": url}
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = destination.with_suffix(destination.suffix + ".part")
        _pace(self.pacing)
        try:
            with self._http.stream("GET", url, timeout=timeout or self.timeout) as response:
                _check_status("pdf", response.status_code, not_found_is_api_change=False)
                size = 0
                head = b""
                with tmp.open("wb") as handle:
                    for chunk in response.iter_bytes():
                        if len(head) < 1024:
                            head += chunk[: 1024 - len(head)]
                        size += len(chunk)
                        if size > max_bytes:
                            raise UsageError(
                                f"el PDF supera el máximo de {max_bytes // (1024 * 1024)} MB",
                                extra={"url": url},
                            )
                        handle.write(chunk)
                if b"%PDF" not in head:
                    content_type = response.headers.get("content-type") or "desconocido"
                    raise NotFoundError(
                        f"el enlace no devuelve un PDF (tipo {content_type}); "
                        "abre la convocatoria en la web oficial",
                        extra={"url": url},
                    )
        except httpx.TimeoutException as exc:
            tmp.unlink(missing_ok=True)
            raise UpstreamError(f"tiempo agotado al descargar {url}") from exc
        except httpx.HTTPError as exc:
            tmp.unlink(missing_ok=True)
            raise UpstreamError(f"no se pudo descargar {url}") from exc
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        tmp.replace(destination)
        return destination.stat().st_size
