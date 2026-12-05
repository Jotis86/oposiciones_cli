"""`oposiciones abiertas`: convocatorias con inscripción abierta o a punto de abrirse."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

import typer

from ..normalize import today as today_madrid
from ..runtime import emit, ensure_index, state_of
from .calendario import calendario_payload
from .common import apply_output, filtros_personales, source_info, tipo_filter, warn_grupo


def register(app: typer.Typer) -> None:
    def abiertas(
        ctx: typer.Context,
        en: Annotated[
            int | None,
            typer.Option("--en", help="Cierres en los próximos N días (por defecto 30)."),
        ] = None,
        dias: Annotated[int | None, typer.Option("--dias", hidden=True)] = None,
        calendario: Annotated[
            bool,
            typer.Option("--calendario", help="Agrupa los cierres por mes en vez de listarlos."),
        ] = False,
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
        nivel, turno_filtro = filtros_personales(
            state, mi_nivel, turno, sin_grupo=incluir_sin_grupo, grupo=grupo
        )
        pedido = en if en is not None else dias
        plazo_dias = max(0, pedido if pedido is not None else 30)

        def run():
            limite = 500 if calendario and limit == 50 else limit
            if calendario:
                return calendario_payload(
                    state,
                    dias=max(0, pedido if pedido is not None else 90),
                    comunidad=comunidad,
                    grupo=grupo,
                    mi_nivel=nivel,
                    turno=turno_filtro,
                    sin_grupo=incluir_sin_grupo,
                    incluir_bolsas=incluir_bolsas,
                    limit=limite,
                )
            index = ensure_index(state)
            rows = index.plazos(
                dias=plazo_dias,
                solo_abiertos=not proximos,
                incluir_proximos=proximos,
                comunidad=comunidad,
                provincia=provincia,
                grupo=grupo.upper() if grupo else None,
                mi_nivel=nivel,
                turno=turno_filtro,
                sin_grupo=incluir_sin_grupo,
                tipo=tipo_filter(incluir_bolsas),
                limit=max(1, limite),
            )
            today = today_madrid()
            warn_grupo(state, grupo)
            return {
                "plazos": rows,
                "count": len(rows),
                "desde": today.isoformat(),
                "hasta": (today + timedelta(days=plazo_dias)).isoformat(),
                "modo": "proximos" if proximos else "abiertos",
                "source": source_info(index),
            }

        emit(run, state)

    app.command(
        "abiertas",
        rich_help_panel="Consultar",
        help="Inscripciones abiertas o que empiezan pronto.",
    )(abiertas)
    app.command("plazos", hidden=True)(abiertas)
