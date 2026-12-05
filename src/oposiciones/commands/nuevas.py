"""`oposiciones nuevas`: convocatorias publicadas en los últimos días."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

import typer

from ..normalize import today as today_madrid
from ..runtime import emit, ensure_index, state_of
from .common import (
    apply_output,
    filtros_personales,
    limit_offset,
    list_payload,
    source_info,
    tipo_filter,
    warn_grupo,
)


def register(app: typer.Typer) -> None:
    @app.command("nuevas", rich_help_panel="Consultar")
    def nuevas(
        ctx: typer.Context,
        dias: Annotated[int, typer.Option("--dias", help="Ventana en días (por defecto 7).")] = 7,
        ambito: Annotated[
            str | None, typer.Option("--ambito", help="NACIONAL, AUTONÓMICO, LOCAL o INTERNACIONAL.")
        ] = None,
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
        incluir_sin_grupo: Annotated[
            bool,
            typer.Option(
                "--incluir-sin-grupo",
                help="Con --grupo o --mi-nivel, incluye también las convocatorias sin grupo "
                "conocido (muchas locales del BOE no lo indican).",
            ),
        ] = False,
        incluir_bolsas: Annotated[
            bool, typer.Option("--incluir-bolsas", help="Incluye bolsas de empleo.")
        ] = False,
        limit: Annotated[int, typer.Option("--limit", help="Máximo de resultados.")] = 20,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Convocatorias publicadas en los últimos días."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        nivel, turno_filtro = filtros_personales(
            state, mi_nivel, turno, sin_grupo=incluir_sin_grupo, grupo=grupo
        )

        def run():
            index = ensure_index(state)
            end = today_madrid()
            warn_grupo(state, grupo)
            start = end - timedelta(days=max(0, dias))
            records, total = index.search(
                desde=start.isoformat(),
                hasta=end.isoformat(),
                ambito=ambito,
                comunidad=comunidad,
                provincia=provincia,
                grupo=grupo.upper() if grupo else None,
                mi_nivel=nivel,
                turno=turno_filtro,
                sin_grupo=incluir_sin_grupo,
                tipo=tipo_filter(incluir_bolsas),
                sort="fecha",
                limit=max(1, limit),
                offset=limit_offset(state, limit),
            )
            return list_payload(
                records,
                total,
                state=state,
                source=source_info(index),
                extra={"desde": start.isoformat(), "hasta": end.isoformat()},
            )

        emit(run, state)
