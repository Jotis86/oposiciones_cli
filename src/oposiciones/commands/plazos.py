"""`oposiciones plazos`: convocatorias con inscripción abierta."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

import typer

from ..normalize import today as today_madrid
from ..runtime import emit, ensure_index, state_of
from .common import apply_output, filtros_personales, source_info, tipo_filter, warn_grupo


def register(app: typer.Typer) -> None:
    @app.command("plazos")
    def plazos(
        ctx: typer.Context,
        dias: Annotated[
            int, typer.Option("--dias", help="Cierres en los próximos N días (por defecto 30).")
        ] = 30,
        proximos: Annotated[
            bool, typer.Option("--proximos", help="Muestra plazos que aún no han empezado.")
        ] = False,
        comunidad: Annotated[
            str | None, typer.Option("--comunidad", help="Comunidad autónoma.")
        ] = None,
        provincia: Annotated[
            str | None, typer.Option("--provincia", help="Provincia o comunidad.")
        ] = None,
        grupo: Annotated[
            str | None, typer.Option("--grupo", help="A1, A2, B, C1, C2 o SIN.")
        ] = None,
        mi_nivel: Annotated[
            str | None,
            typer.Option(
                "--mi-nivel",
                help="Tu titulación más alta (grado, master, diplomatura, tecnico-superior, "
                "bachillerato, tecnico, eso...). Orientativo: compara el nivel, no el título.",
            ),
        ] = None,
        turno: Annotated[
            str | None,
            typer.Option(
                "--turno", help="Solo con plazas de ese turno: libre, interna o discapacidad."
            ),
        ] = None,
        incluir_bolsas: Annotated[
            bool, typer.Option("--incluir-bolsas", help="Incluye bolsas de empleo.")
        ] = False,
        limit: Annotated[int, typer.Option("--limit", help="Máximo de resultados.")] = 50,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Convocatorias cuya inscripción está abierta o empieza pronto."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        nivel, turno_filtro = filtros_personales(state, mi_nivel, turno)

        def run():
            index = ensure_index(state)
            rows = index.plazos(
                dias=max(0, dias),
                solo_abiertos=not proximos,
                incluir_proximos=proximos,
                comunidad=comunidad,
                provincia=provincia,
                grupo=grupo.upper() if grupo else None,
                mi_nivel=nivel,
                turno=turno_filtro,
                tipo=tipo_filter(incluir_bolsas),
                limit=max(1, limit),
            )
            today = today_madrid()
            warn_grupo(state, grupo)
            return {
                "plazos": rows,
                "count": len(rows),
                "desde": today.isoformat(),
                "hasta": (today + timedelta(days=max(0, dias))).isoformat(),
                "modo": "proximos" if proximos else "abiertos",
                "source": source_info(index),
            }

        emit(run, state)
