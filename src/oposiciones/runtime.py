"""Estado compartido, índice perezoso, errores y salida de los comandos."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, NoReturn

import typer

from . import config, progreso, views
from .cache import Cache
from .db import Index, UserStore
from .errors import InternalError, OfflineError, OposicionesError
from .http import Fetcher
from .normalize import parse_date
from .normalize import today as today_madrid
from .output import render_error
from .providers import boe_convocatorias, pag


@dataclass
class State:
    cache: Cache
    data_dir: Path
    refresh: bool = False
    # `actualizar` (sin --rapido): completar todos los días de BOE.
    boe_completo: bool = False
    # Calidad de la última lectura del BOE (``boe_convocatorias.calidad``).
    boe_calidad: dict[str, Any] | None = None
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
    """Devuelve el índice local.

    No actualiza nada por su cuenta: si ya existe, se usa tal cual (aunque tenga unos días) y
    se avisa. Solo se construye la primera vez o cuando un comando lo pide con ``refresh``
    (``actualizar`` o ``--refresh``).
    """
    index = state.index
    usable = index.exists and index.count() > 0

    if state.offline:
        if usable:
            _avisar_estado(state, index)
            return index
        raise OfflineError(
            "modo offline: no hay índice local; ejecuta antes sin --offline"
        )

    if usable and not state.refresh:
        _avisar_estado(state, index)
        return index

    progreso.cabecera(_cabecera(state, usable))
    paso_pag = progreso.Paso("PAG", "descargando las convocatorias del Punto de Acceso General")
    try:
        try:
            fetched = pag.fetch(state.fetcher)
            records = (
                fetched.parsed if fetched.parsed is not None else pag.parse(fetched.body)
            )
        except Exception as error:
            paso_pag.falla(
                error.message if isinstance(error, OposicionesError) else "error inesperado"
            )
            raise
        paso_pag.fin(
            f"{len(records):,}".replace(",", ".") + " convocatorias"
            + (" (copia en caché)" if fetched.cached else "")
        )
        source = fetched.ref("PAG - Buscador de convocatorias de empleo público")
        for record in records:
            record["source"] = source
        hoy = today_madrid()
        desde = _desde_boe(state, index, hoy)
        correcciones: dict[str, list[dict[str, Any]]] = {}
        registros, boe_ok = _convocatorias_boe(state, records, desde, hoy, correcciones)
        for record in records:  # las del PAG: solo el nuevo plazo y el aviso
            if record.get("boe_id") in correcciones:
                boe_convocatorias.anotar(record, correcciones[record["boe_id"]])
        records += registros
        paso_indice = progreso.Paso("Índice", "guardando")
        index.rebuild(records, source)
        paso_indice.fin(f"{len(records):,}".replace(",", ".") + " convocatorias")
        index.set_meta("boe_intentado", "1")
        if boe_ok:
            index.set_meta("boe_desde", desde.isoformat())
            index.set_meta("boe_correcciones", json.dumps(correcciones, ensure_ascii=False))
        if state.boe_calidad is not None:
            index.set_meta("boe_calidad", json.dumps(state.boe_calidad, ensure_ascii=False))
            for alerta in boe_convocatorias.alertas(state.boe_calidad):
                _aviso(state, f"BOE: {alerta}")
        if fetched.stale:
            state.warnings.append(
                "el índice se ha construido con una copia antigua del PAG"
            )
        _avisar_estado(state, index)
        return index
    except OposicionesError as error:
        if usable:
            state.warnings.append(
                f"no se pudo actualizar el índice ({error.message}); uso la copia local"
            )
            _avisar_estado(state, index)
            return index
        raise


def _cabecera(state: State, habia_indice: bool) -> str:
    """Qué se va a hacer y cuánto suele tardar, para quien no sabe que se lee el BOE."""
    if not habia_indice:
        return (
            f"Primera vez: preparo los datos (PAG + los últimos {config.BOE_DIAS_INICIAL} días "
            "del BOE). Suele tardar 1-2 minutos; después las consultas son instantáneas."
        )
    if state.boe_completo:
        return (
            f"Actualizando: PAG + {config.BOE_DIAS} días del BOE. Lo ya leído está en caché: "
            "suele tardar menos de 1 minuto; la primera vez que se completan los "
            f"{config.BOE_DIAS} días, unos 8-10 minutos."
        )
    return "Actualizando: PAG + BOE reciente. Suele tardar menos de 1 minuto."


def _aviso(state: State, texto: str) -> None:
    if texto not in state.warnings:
        state.warnings.append(texto)


def _avisar_estado(state: State, index: Index) -> None:
    """Avisa de datos viejos o de una cobertura parcial, sin bloquear el comando."""
    if not index.exists or index.count() == 0:
        return
    last_ts = index.last_sync_ts()
    if not last_ts or time.time() - last_ts > config.TTL_INDEX:
        fecha = (index.meta().get("last_sync_iso") or "")[:10]
        cuando = f"de {fecha}" if fecha else "antiguos"
        _aviso(
            state,
            f"los datos son {cuando}; `oposiciones actualizar` los pone al día",
        )
    # Si el índice no tiene ninguna ficha del BOE no hay una cobertura que anunciar; los
    # índices antiguos con BOE sí se detectan por su ficha más antigua.
    desde = parse_date(index.boe_desde())
    if desde is None:
        if index.meta().get("boe_intentado"):
            _aviso(
                state,
                "el índice no tiene convocatorias del BOE; "
                "`oposiciones actualizar` las añade",
            )
        return
    cobertura = cobertura_boe(index)
    if cobertura is not None and not cobertura["completa"]:
        _aviso(
            state,
            f"cobertura del BOE: últimos {cobertura['boe_dias']} de {config.BOE_DIAS} días; "
            "`oposiciones actualizar` la completa",
        )


def cobertura_boe(index: Index) -> dict[str, Any] | None:
    """Días del BOE que cubre el índice, en una forma que un agente puede leer.

    ``None`` si el índice no tiene ninguna ficha del BOE (no hay cobertura que medir).
    """
    desde = parse_date(index.boe_desde())
    if desde is None:
        return None
    dias = max(0, (today_madrid() - desde).days)
    return {
        "boe_dias": min(dias, config.BOE_DIAS),
        "boe_dias_total": config.BOE_DIAS,
        "completa": dias >= config.BOE_DIAS,
        "boe_desde": desde.isoformat(),
    }


def _desde_boe(state: State, index: Index, hoy: date) -> date:
    """Primer día del BOE que hay que leer.

    La primera vez, solo la última semana. Después se respeta la cobertura que ya haya:
    ``actualizar`` la amplía a ``config.BOE_DIAS`` y ``--rapido`` no la toca.
    """
    max_atras = hoy - timedelta(days=config.BOE_DIAS)
    if state.boe_completo:
        return max_atras
    cubierto = parse_date(index.boe_desde())
    if cubierto is None:
        return max(max_atras, hoy - timedelta(days=config.BOE_DIAS_INICIAL))
    return max(max_atras, min(cubierto, hoy))


def _convocatorias_boe(
    state: State,
    pag_records: list[dict[str, Any]],
    desde: date,
    hasta: date,
    correcciones: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Convocatorias del BOE entre dos fechas que el PAG no tiene.

    El PAG solo recoge una parte (sobre todo, pocas locales) y con 1-3 días de retraso. Si el
    BOE falla, el índice se construye igual con el PAG y se avisa.

    Devuelve las fichas y si se pudieron leer todos los días: solo entonces se avanza la
    cobertura guardada en el índice.
    """
    conocidos = {r["boe_id"] for r in pag_records if r.get("boe_id")}
    barras: dict[str, progreso.Barra] = {}

    def progreso_dias(n: int, total: int) -> None:
        if "dias" not in barras:
            barras["dias"] = progreso.Barra("BOE días", total, "sumarios")
        barras["dias"].avanza(n - 1)

    def progreso_anuncios(n: int, total: int) -> None:
        if "anuncios" not in barras:
            if "dias" in barras:
                barras["dias"].fin(f"{total_dias(barras['dias'])} sumarios leídos")
            minutos = max(1, round(total * config.PACING_SECONDS / 60 + 0.5))
            barras["anuncios"] = progreso.Barra(
                "BOE", total, "anuncios",
                aviso=(
                    f"leyendo {total} anuncios de convocatorias del BOE; sin caché puede "
                    f"tardar unos {minutos} min"
                ) if total > 50 else None,
            )
        barras["anuncios"].avanza(n - 1)

    def total_dias(barra: progreso.Barra) -> str:
        return f"{barra.total:,}".replace(",", ".")

    try:
        # Los documentos del BOE no cambian: no se fuerzan aunque `actualizar` refresque el
        # PAG, o cada ejecución volvería a descargar los días ya leídos.
        with Fetcher(
            state.cache, refresh=False, offline=state.offline, timeout=state.timeout
        ) as boe_fetcher:
            dudosos: list[dict[str, Any]] = []
            registros, avisos = boe_convocatorias.sincronizar(
                boe_fetcher, desde, hasta, conocidos, progreso_anuncios, dudosos,
                progreso_dias=progreso_dias, correcciones=correcciones,
            )
        if "dias" in barras and "anuncios" not in barras:
            barras["dias"].fin(f"{total_dias(barras['dias'])} sumarios leídos")
        if "anuncios" in barras:
            barras["anuncios"].fin(
                f"{len(registros)} convocatorias que no están en el PAG"
                f" ({barras['anuncios'].total} anuncios leídos)"
            )
    except Exception as error:  # noqa: BLE001 - el BOE nunca debe impedir actualizar con el PAG
        for barra in barras.values():
            barra.fin("interrumpido")
        detalle = error.message if isinstance(error, OposicionesError) else type(error).__name__
        state.warnings.append(f"BOE: no se pudieron incorporar sus convocatorias ({detalle})")
        return [], False
    fuente = {"name": "BOE - Sumario diario (sección 2B)", "url": config.BOE_SUMARIO,
              "cached": False}
    for registro in registros:
        registro["source"] = fuente
    state.warnings.extend(f"BOE: {aviso}" for aviso in avisos)
    state.boe_calidad = boe_convocatorias.calidad(registros, dudosos)
    dias_ok = not any(aviso.startswith("no se pudo leer el BOE del") for aviso in avisos)
    return registros, dias_ok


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
