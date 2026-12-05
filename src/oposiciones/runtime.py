"""Estado compartido, índice perezoso, errores y salida de los comandos."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

import typer

from . import config, views
from .cache import Cache
from .db import Index, UserStore
from .errors import InternalError, OfflineError, OposicionesError
from .http import Fetcher
from .output import render_error
from .providers import pag


@dataclass
class State:
    cache: Cache
    data_dir: Path
    refresh: bool = False
    offline: bool = False
    timeout: float = config.TIMEOUT_SECONDS
    output_format: str = "json"
    fields: str | None = None
    color: bool = True
    page: int = 1
    limit: int = 20
    warnings: list[str] = field(default_factory=list)
    _fetcher: Fetcher | None = field(default=None, repr=False)
    _index: Index | None = field(default=None, repr=False)
    _user: UserStore | None = field(default=None, repr=False)

    @property
    def fetcher(self) -> Fetcher:
        if self._fetcher is None:
            self._fetcher = Fetcher(
                self.cache,
                refresh=self.refresh,
                offline=self.offline,
                timeout=self.timeout,
            )
        return self._fetcher

    @property
    def index_path(self) -> Path:
        return self.cache.root / "index.db"

    @property
    def index(self) -> Index:
        if self._index is None:
            self._index = Index(self.index_path)
            self._index.init()
        return self._index

    @property
    def user(self) -> UserStore:
        if self._user is None:
            self._user = UserStore(self.data_dir / "oposiciones.db")
        return self._user


def ensure_index(state: State) -> Index:
    """Devuelve un índice utilizable, actualizándolo si toca."""
    index = state.index
    usable = index.exists and index.count() > 0

    if state.offline:
        if usable:
            return index
        raise OfflineError(
            "modo offline: no hay índice local; ejecuta antes sin --offline"
        )

    if not state.refresh and usable and index.is_fresh(config.TTL_INDEX):
        return index

    try:
        fetched = pag.fetch(state.fetcher)
        records = fetched.parsed if fetched.parsed is not None else pag.parse(fetched.body)
        source = fetched.ref("PAG - Buscador de convocatorias de empleo público")
        for record in records:
            record["source"] = source
        index.rebuild(records, source)
        if fetched.stale:
            state.warnings.append(
                "el índice se ha construido con una copia antigua del PAG"
            )
        return index
    except OposicionesError as error:
        if usable:
            state.warnings.append(
                f"no se pudo actualizar el índice ({error.message}); uso la copia local"
            )
            return index
        raise


def fail(error: OposicionesError) -> NoReturn:
    typer.echo(render_error(error), err=True)
    raise typer.Exit(error.exit_code)


def emit(
    produce: Callable[[], Any],
    state: State,
    fmt: str | None = None,
    fields: str | None = None,
) -> Any:
    try:
        payload = produce()
        text = views.render_payload(
            payload,
            fmt or state.output_format,
            fields or state.fields,
            color=state.color,
            page=state.page,
        )
    except (typer.Exit, typer.Abort):
        raise
    except OposicionesError as error:
        fail(error)
    except Exception as exc:  # noqa: BLE001 - no filtrar valores de la respuesta
        fail(InternalError(f"error interno inesperado: {type(exc).__name__}"))
    for warning in state.warnings:
        typer.echo(f"aviso: {warning}", err=True)
    typer.echo(text)
    return payload


def produce(action: Callable[[], Any]) -> Any:
    """Como emit, pero sin escribir el resultado (para comandos con --out)."""
    try:
        return action()
    except (typer.Exit, typer.Abort):
        raise
    except OposicionesError as error:
        fail(error)
    except Exception as exc:  # noqa: BLE001
        fail(InternalError(f"error interno inesperado: {type(exc).__name__}"))


def state_of(ctx: typer.Context) -> State:
    return ctx.obj


def write(path: Path, text: str) -> None:
    target = path.expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
