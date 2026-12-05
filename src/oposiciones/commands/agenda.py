"""`oposiciones agenda`: tus fechas (plazos de favoritos y exámenes) y exportación a .ics."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer

from .. import agenda, ics
from ..errors import UsageError
from ..normalize import today as today_madrid
from ..runtime import emit, ensure_index, fail, produce, state_of, write
from .common import apply_output, source_info

AYUDA = (
    "Tus próximas fechas: apertura y cierre de plazo de tus favoritos y exámenes de lo que "
    "sigues (oposiciones seguir).\n\n"
    "Con --ics FICHERO las exporta a un calendario para importar en Google Calendar, Outlook o "
    "el móvil (aviso 3 días antes del cierre y 7 antes del examen). Al volver a importarlo se "
    "actualizan los eventos en vez de duplicarse. --ics - lo escribe por la salida estándar."
)


def register(app: typer.Typer) -> None:
    @app.command("agenda", help=AYUDA, rich_help_panel="Mi espacio")
    def agenda_command(
        ctx: typer.Context,
        en: Annotated[
            int | None,
            typer.Option("--en", help="Fechas de los próximos N días (defecto 180)."),
        ] = None,
        dias: Annotated[int | None, typer.Option("--dias", hidden=True)] = None,
        ics_path: Annotated[
            str | None, typer.Option("--ics", help="Exporta a un fichero .ics (o - para stdout).")
        ] = None,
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
        pedido = en if en is not None else dias
        dias = 180 if pedido is None else pedido
        if dias < 0:
            fail(UsageError("--en no puede ser negativo"))

        def eventos() -> tuple[list[dict[str, Any]], Any]:
            index = ensure_index(state)
            return agenda.fechas(index, state.user, today_madrid(), dias), index

        if ics_path == "-":
            lista, _ = produce(eventos)
            typer.echo(ics.calendario(agenda.a_ics(lista)), nl=False)
            return

        def run() -> dict[str, Any]:
            lista, index = eventos()
            payload: dict[str, Any] = {
                "eventos": lista,
                "count": len(lista),
                "desde": today_madrid().isoformat(),
                "dias": dias,
                "source": source_info(index),
            }
            if ics_path:
                destino = Path(ics_path).expanduser()
                write(destino, ics.calendario(agenda.a_ics(lista)))
                payload["ics"] = str(destino)
            if not lista and not state.user.list() and not state.user.follows():
                state.warnings.append(
                    "no tienes favoritos ni seguimientos: añade con `oposiciones favoritos add "
                    "REF` o `oposiciones seguir REF`"
                )
            return payload

        emit(run, state)
