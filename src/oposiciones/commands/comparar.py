"""`oposiciones comparar`: diferencias entre dos convocatorias."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from ..db import refresh_states
from ..runtime import emit, ensure_index, state_of
from .common import apply_output, get_record

_FIELDS = (
    "titulo",
    "organismo",
    "ambito",
    "comunidad",
    "provincia",
    "grupo_codigo",
    "cuerpo",
    "seleccion",
    "via",
    "tipo",
    "plazas.convocadas",
    "fecha_publicacion",
    "cierre",
    "estado",
    "requisitos",
    "observaciones",
)


def _value(record: dict[str, Any], field: str) -> Any:
    current: Any = record
    for part in field.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def _summary(record: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "referencia",
        "titulo",
        "organismo",
        "ambito",
        "comunidad",
        "provincia",
        "grupo_codigo",
        "cuerpo",
        "seleccion",
        "via",
        "tipo",
        "plazas",
        "fecha_publicacion",
        "cierre",
        "estado",
    )
    return {key: record.get(key) for key in keys}


def register(app: typer.Typer) -> None:
    @app.command("comparar", rich_help_panel="Avanzado")
    def comparar(
        ctx: typer.Context,
        a: Annotated[
            str, typer.Argument(help="Primera referencia: 223601 o BOE-A-2026-...")
        ],
        b: Annotated[
            str, typer.Argument(help="Segunda referencia: 223601 o BOE-A-2026-...")
        ],
        campos: Annotated[
            str | None,
            typer.Option("--campos", help="Lista de campos separados por comas."),
        ] = None,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Compara dos convocatorias campo a campo."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        def run():
            index = ensure_index(state)
            first = refresh_states(get_record(index, a))
            second = refresh_states(get_record(index, b))
            fields = [part.strip() for part in campos.split(",")] if campos else list(_FIELDS)
            differences = []
            for field in fields:
                left = _value(first, field)
                right = _value(second, field)
                if left != right:
                    differences.append({"campo": field, "a": left, "b": right})
            return {
                "a": _summary(first),
                "b": _summary(second),
                "diferencias": differences,
                "count": len(differences),
            }

        emit(run, state)
