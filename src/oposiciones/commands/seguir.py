"""`oposiciones seguir`: novedades de una convocatoria en el BOE tras su publicación."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

import typer

from .. import config
from ..errors import NotFoundError, UsageError
from ..normalize import norm, parse_date
from ..normalize import today as today_madrid
from ..providers import boe
from ..runtime import emit, ensure_index, fail, state_of
from ..seguimiento import original_desde_documento, revisar
from .common import apply_output, get_record

MAX_DIAS = 400

AYUDA = (
    "Sigue una convocatoria en el BOE: admitidos, examen, aprobados, nombramientos.\n\n"
    "Cada anuncio se confirma porque cita la convocatoria (su fecha y su cuerpo). Solo cubre "
    "lo publicado en el BOE: sobre todo convocatorias estatales.\n\n"
    "Sin referencia, revisa todas las que sigues y muestra solo lo nuevo (útil en un cron "
    "diario)."
)

AVISO_AMBITO = (
    "en las convocatorias {ambito} el BOE suele publicar solo el anuncio inicial: las listas, "
    "fechas y notas salen en el boletín autonómico o provincial y en la web del organismo"
)


def _revisar(state: Any, seguimiento: dict[str, Any], max_dias: int) -> list[dict[str, Any]]:
    """Revisa los días pendientes de un seguimiento y devuelve los anuncios nuevos."""
    referencia = seguimiento["referencia"]
    hoy = today_madrid()
    revisado = parse_date(seguimiento.get("revisado_hasta"))
    inicio = revisado + timedelta(days=1) if revisado else parse_date(seguimiento["desde"])
    if inicio is None or inicio > hoy:
        return []
    if (hoy - inicio).days + 1 > max_dias:
        inicio = hoy - timedelta(days=max_dias - 1)
        state.warnings.append(
            f"{referencia}: solo se revisan los últimos {max_dias} días del BOE; usa "
            "--max-dias para ampliar"
        )
    dias = (hoy - inicio).days + 1
    if dias > 14 and not state.offline:
        minutos = max(1, round(dias * 6 / 7 * config.PACING_SECONDS / 60))
        typer.echo(
            f"revisando {dias} días del BOE para {referencia} ({inicio} a {hoy}); sin caché "
            f"puede tardar unos {minutos} min",
            err=True,
        )
    documento = boe.fetch_document(state.fetcher, seguimiento["boe_id"])
    resultado = revisar(state.fetcher, original_desde_documento(documento), inicio, hoy)
    state.warnings.extend(f"{referencia}: {aviso}" for aviso in resultado.avisos)
    if resultado.revisado_hasta is not None:
        state.user.set_reviewed(referencia, resultado.revisado_hasta.isoformat())
    nuevos: list[dict[str, Any]] = state.user.add_events(referencia, resultado.eventos)
    return nuevos


def _proximo_examen(eventos: list[dict[str, Any]]) -> dict[str, Any] | None:
    hoy = today_madrid().isoformat()
    futuros = [e for e in eventos if e.get("fecha_examen") and e["fecha_examen"] >= hoy]
    if not futuros:
        return None
    evento = max(futuros, key=lambda e: e["fecha"])
    return {
        "fecha": evento["fecha_examen"],
        "boe_id": evento["boe_id"],
        "evidencia": evento.get("examen_evidencia"),
    }


def _seguir_uno(state: Any, referencia: str, desde: str | None, max_dias: int) -> dict[str, Any]:
    index = ensure_index(state)
    record = get_record(index, referencia)
    ref = str(record["referencia"])
    seguimiento = state.user.get_follow(ref)
    if seguimiento is not None and desde:
        state.warnings.append(
            f"ya sigues {ref} desde el {seguimiento['desde']}; --desde solo se usa al empezar"
        )
    if seguimiento is None:
        boe_id = record.get("boe_id") or boe.extract_boe_id(
            (record.get("enlaces") or {}).get("pdf")
        )
        if not boe_id:
            raise UsageError(
                f"la convocatoria {ref} no está publicada en el BOE; seguir solo funciona con "
                "convocatorias del BOE (sobre todo estatales)"
            )
        documento = boe.fetch_document(state.fetcher, boe_id)
        publicada = parse_date(documento.get("fecha_publicacion")) or parse_date(
            record.get("fecha_publicacion")
        )
        inicio = parse_date(desde) if desde else (
            publicada + timedelta(days=1) if publicada else today_madrid()
        )
        if inicio is None:
            raise UsageError("--desde debe ser una fecha ISO (YYYY-MM-DD)")
        state.user.follow(ref, boe_id, record.get("titulo"), record.get("ambito"),
                          inicio.isoformat())
        seguimiento = state.user.get_follow(ref)
    assert seguimiento is not None
    ambito = seguimiento.get("ambito") or ""
    if ambito and norm(ambito) != "nacional":
        state.warnings.append(AVISO_AMBITO.format(ambito=ambito.lower()))
    nuevos = _revisar(state, seguimiento, max_dias)
    eventos = state.user.events(ref)
    seguimiento = state.user.get_follow(ref) or seguimiento
    return {
        "seguimiento": {
            "referencia": ref,
            "titulo": seguimiento.get("titulo"),
            "boe_id": seguimiento.get("boe_id"),
            "ambito": seguimiento.get("ambito"),
            "desde": seguimiento.get("desde"),
            "revisado_hasta": seguimiento.get("revisado_hasta"),
        },
        "eventos": eventos,
        "count": len(eventos),
        "nuevos": len(nuevos),
        "proximo_examen": _proximo_examen(eventos),
    }


def _novedades(state: Any, max_dias: int) -> dict[str, Any]:
    novedades: list[dict[str, Any]] = []
    seguimientos = state.user.follows()
    for seguimiento in seguimientos:
        for evento in _revisar(state, seguimiento, max_dias):
            novedades.append({"referencia": seguimiento["referencia"], **evento})
    novedades.sort(key=lambda e: (e["fecha"], e["referencia"]))
    return {
        "novedades": novedades,
        "count": len(novedades),
        "seguimientos": len(seguimientos),
        "revisado_hasta": today_madrid().isoformat(),
    }


def register(app: typer.Typer) -> None:
    @app.command("seguir", help=AYUDA, rich_help_panel="Mi espacio")
    def seguir(
        ctx: typer.Context,
        referencia: Annotated[
            str | None,
            typer.Argument(
                help="Referencia del PAG (223601) o ID del BOE (BOE-A-...). "
                "Sin ella: novedades de todas."
            ),
        ] = None,
        lista: Annotated[
            bool, typer.Option("--lista", help="Lista las convocatorias que sigues.")
        ] = False,
        dejar: Annotated[
            bool, typer.Option("--dejar", help="Deja de seguir la convocatoria.")
        ] = False,
        desde: Annotated[
            str | None,
            typer.Option("--desde", help="Primer día a revisar (YYYY-MM-DD) al empezar a seguir."),
        ] = None,
        max_dias: Annotated[
            int,
            typer.Option("--max-dias", help=f"Máximo de días del BOE a revisar (defecto {MAX_DIAS})."),
        ] = MAX_DIAS,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)
        if max_dias < 1:
            fail(UsageError("--max-dias debe ser mayor que 0"))
        if (dejar or desde) and not referencia:
            fail(UsageError("--dejar y --desde necesitan una referencia"))
        if desde and parse_date(desde) is None:
            fail(UsageError("--desde debe ser una fecha ISO (YYYY-MM-DD)"))

        def run() -> dict[str, Any]:
            if lista:
                filas = state.user.follows()
                return {"seguimientos": filas, "count": len(filas)}
            if dejar:
                assert referencia is not None
                if not state.user.unfollow(referencia):
                    raise NotFoundError(f"no sigues la convocatoria {referencia}")
                return {"dejado": referencia}
            if referencia:
                return _seguir_uno(state, referencia, desde, max_dias)
            return _novedades(state, max_dias)

        emit(run, state)
