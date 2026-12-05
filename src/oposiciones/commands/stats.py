"""`oposiciones estadisticas`: estadísticas de empleo público (alias: stats)."""

from __future__ import annotations

from typing import Annotated

import typer

from .. import config
from ..errors import UsageError
from ..runtime import emit, ensure_index, fail, state_of
from .common import apply_output, parse_iso, source_info, tipo_filter


def register(app: typer.Typer) -> None:
    def stats(
        ctx: typer.Context,
        por: Annotated[
            str,
            typer.Option(
                "--por",
                help="comunidad, provincia, organismo, grupo, ambito, mes, via, tipo-personal o tipo.",
            ),
        ] = "comunidad",
        desde: Annotated[
            str | None, typer.Option("--desde", help="Publicación desde (YYYY-MM-DD).")
        ] = None,
        hasta: Annotated[
            str | None, typer.Option("--hasta", help="Publicación hasta (YYYY-MM-DD).")
        ] = None,
        abiertas: Annotated[
            bool, typer.Option("--abiertas", help="Solo convocatorias con inscripción abierta.")
        ] = False,
        incluir_bolsas: Annotated[
            bool, typer.Option("--incluir-bolsas", help="Incluye bolsas de empleo.")
        ] = False,
        top: Annotated[int, typer.Option("--top", help="Número de filas por categoría.")] = 15,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Cuenta convocatorias y plazas por comunidad, organismo, grupo o mes."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)
        if por not in config.STATS_FIELDS:
            fail(
                UsageError("--por debe ser uno de: " + ", ".join(sorted(config.STATS_FIELDS)))
            )

        def run():
            index = ensure_index(state)
            result = index.stats(
                por=por,
                desde=parse_iso(desde, "--desde"),
                hasta=parse_iso(hasta, "--hasta"),
                abiertas=abiertas,
                tipo=tipo_filter(incluir_bolsas),
                top=max(1, top),
            )
            for row in result.get("filas", []):
                if not row.get("clave"):
                    row["clave"] = (
                        "NACIONAL" if por == "comunidad" else "(sin dato)"
                    )
            return {
                "periodo": {"desde": desde, "hasta": hasta},
                "por": por,
                **result,
                "source": source_info(index),
            }

        emit(run, state)

    app.command(
        "estadisticas", rich_help_panel="Avanzado", help="Estadísticas de empleo público."
    )(stats)
    app.command("stats", hidden=True)(stats)
