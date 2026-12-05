"""`oposiciones ver`: ficha completa de una convocatoria (alias: detalle)."""

from __future__ import annotations

from typing import Annotated

import typer

from ..db import refresh_states
from ..errors import NotFoundError, OfflineError
from ..providers import boe
from ..runtime import emit, ensure_index, state_of
from .common import apply_output, get_record


def register(app: typer.Typer) -> None:
    def detalle(
        ctx: typer.Context,
        referencia: Annotated[
            str,
            typer.Argument(
                help="Referencia del PAG (223601) o ID del BOE (BOE-A-2026-25610)."
            ),
        ],
        boe_only: Annotated[
            bool, typer.Option("--boe", help="Consulta directamente un documento del BOE.")
        ] = False,
        texto: Annotated[
            bool, typer.Option("--texto", help="Incluye el texto oficial del BOE si existe.")
        ] = False,
        raw: Annotated[
            bool, typer.Option("--raw", help="Incluye los campos originales del PAG.")
        ] = False,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Muestra todos los datos disponibles de una convocatoria."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        def run():
            if boe_only:
                document = boe.fetch_document(state.fetcher, referencia)
                return {"boe": document, "source": document.get("source")}

            try:
                index = ensure_index(state)
                record = refresh_states(get_record(index, referencia))
            except (NotFoundError, OfflineError):
                # Un ID del BOE que no está en el índice (o sin índice offline) sigue
                # mostrando el documento oficial; el resto de referencias no encontradas sí
                # son un error.
                if not referencia.upper().startswith("BOE-"):
                    raise
                state.warnings.append(
                    "la convocatoria no está en el índice; muestro el documento del BOE"
                )
                document = boe.fetch_document(state.fetcher, referencia)
                return {"boe": document, "source": document.get("source")}

            if texto:
                boe_id = record.get("boe_id") or boe.extract_boe_id(
                    (record.get("enlaces") or {}).get("pdf")
                )
                if boe_id:
                    document = boe.fetch_document(state.fetcher, boe_id)
                    record["texto"] = document["texto"]
                    record["boe"] = {
                        "id": document["boe_id"],
                        "url_html": document["url_html"],
                        "url_xml": document["url_xml"],
                        "url_pdf": document["url_pdf"],
                    }
                else:
                    state.warnings.append(
                        "esta convocatoria no tiene un documento del BOE asociado; "
                        "usa `oposiciones analizar --referencia` para leer su PDF"
                    )
            if not raw:
                record.pop("raw", None)
            return record

        emit(run, state)

    app.command(
        "ver",
        rich_help_panel="Consultar",
        help=(
            "Ficha completa de una convocatoria. REF es el campo 'referencia' del "
            "resultado: 223601 (PAG) o BOE-A-2026-... (BOE)."
        ),
    )(detalle)
    app.command("detalle", hidden=True)(detalle)
