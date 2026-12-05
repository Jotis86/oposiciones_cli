"""`oposiciones favoritos`: gestión local de convocatorias guardadas."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

import typer

from .. import views
from ..db import refresh_states
from ..errors import NotFoundError, UsageError
from ..runtime import emit, ensure_index, fail, state_of
from .common import apply_output, get_record, source_info


def register(app: typer.Typer) -> None:
    favoritos_app = typer.Typer(
        help="Guarda y consulta convocatorias de interés.",
        no_args_is_help=True,
        rich_help_panel="Mi espacio",
    )
    app.add_typer(favoritos_app, name="favoritos")
    for info in app.registered_groups:
        if info.name == "favoritos":
            info.rich_help_panel = "Mi espacio"

    @favoritos_app.command("add")
    def add(
        ctx: typer.Context,
        referencia: Annotated[
            str,
            typer.Argument(
                help="Referencia del PAG (223601) o ID del BOE (BOE-A-2026-25610)."
            ),
        ],
        nota: Annotated[str | None, typer.Option("--nota", help="Nota personal.")] = None,
        tag: Annotated[str | None, typer.Option("--tag", help="Etiqueta libre.")] = None,
    ) -> None:
        """Añade una convocatoria a favoritos."""
        state = state_of(ctx)

        def run():
            index = ensure_index(state)
            record = get_record(index, referencia)
            state.user.add(str(record["referencia"]), nota, tag)
            return {
                "favorito": {
                    "referencia": record["referencia"],
                    "titulo": record.get("titulo"),
                    "nota": nota,
                    "tags": tag,
                },
                "source": source_info(index),
            }

        emit(run, state)

    @favoritos_app.command("remove")
    def remove(
        ctx: typer.Context,
        referencia: Annotated[
            str,
            typer.Argument(
                help="Referencia del PAG (223601) o ID del BOE (BOE-A-2026-25610)."
            ),
        ],
    ) -> None:
        """Elimina una convocatoria de favoritos."""
        state = state_of(ctx)

        def run():
            if not state.user.remove(referencia):
                raise NotFoundError(f"'{referencia}' no está en favoritos")
            return {"eliminado": referencia}

        emit(run, state)

    @favoritos_app.command("list")
    def list_favorites(
        ctx: typer.Context,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Lista los favoritos con su estado actual."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        def run():
            index = ensure_index(state)
            rows = []
            for favorite in state.user.list():
                record = index.get(favorite["referencia"])
                if record is None:
                    rows.append(
                        {
                            "referencia": favorite["referencia"],
                            "en_indice": False,
                            "fecha_publicacion": None,
                            "titulo": None,
                            "organismo": None,
                            "comunidad": None,
                            "grupo_codigo": None,
                            "plazas": None,
                            "estado": None,
                            "cierre": None,
                            "dias_restantes": None,
                            "nota": favorite.get("nota"),
                            "tags": favorite.get("tags"),
                        }
                    )
                    continue
                record = refresh_states(record)
                rows.append(
                    {
                        "referencia": record["referencia"],
                        "en_indice": True,
                        "fecha_publicacion": record.get("fecha_publicacion"),
                        "titulo": record.get("titulo"),
                        "organismo": record.get("organismo"),
                        "comunidad": record.get("comunidad"),
                        "grupo_codigo": record.get("grupo_codigo"),
                        "plazas": (record.get("plazas") or {}).get("convocadas"),
                        "estado": record.get("estado"),
                        "cierre": record.get("cierre"),
                        "dias_restantes": record.get("dias_restantes"),
                        "nota": favorite.get("nota"),
                        "tags": favorite.get("tags"),
                    }
                )
            return {"favoritos": rows, "count": len(rows), "source": source_info(index)}

        emit(run, state)

    @favoritos_app.command("show")
    def show(
        ctx: typer.Context,
        referencia: Annotated[
            str,
            typer.Argument(
                help="Referencia del PAG (223601) o ID del BOE (BOE-A-2026-25610)."
            ),
        ],
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Muestra una convocatoria favorita con todos sus datos."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        def run():
            index = ensure_index(state)
            favorite = state.user.get(referencia)
            if favorite is None:
                raise NotFoundError(f"'{referencia}' no está en favoritos")
            record = index.get(referencia)
            if record is None:
                return {"favorito": favorite, "en_indice": False}
            record = refresh_states(record)
            record["favorito"] = favorite
            record.pop("raw", None)
            return record

        emit(run, state)

    @favoritos_app.command("clear")
    def clear(
        ctx: typer.Context,
        yes: Annotated[bool, typer.Option("--yes", help="Confirma el borrado.")] = False,
    ) -> None:
        """Vacía la lista de favoritos."""
        state = state_of(ctx)
        if not yes:
            fail(UsageError("para vaciar favoritos usa --yes"))

        def run():
            removed = state.user.clear()
            return {"eliminados": removed}

        emit(run, state)

    @favoritos_app.command("export")
    def export(
        ctx: typer.Context,
        out: Annotated[Path, typer.Option("--out", help="Fichero de destino.")],
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto) o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Exporta los favoritos a JSON o CSV."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        def run():
            index = ensure_index(state)
            rows: list[dict[str, Any]] = []
            for favorite in state.user.list():
                record = index.get(favorite["referencia"])
                row: dict[str, Any] = {
                    "referencia": favorite["referencia"],
                    "nota": favorite.get("nota"),
                    "tags": favorite.get("tags"),
                    "en_indice": record is not None,
                }
                if record:
                    record = refresh_states(record)
                    row.update(
                        {
                            "titulo": record.get("titulo"),
                            "organismo": record.get("organismo"),
                            "comunidad": record.get("comunidad"),
                            "provincia": record.get("provincia"),
                            "estado": record.get("estado"),
                            "cierre": record.get("cierre"),
                            "plazas": (record.get("plazas") or {}).get("convocadas"),
                        }
                    )
                rows.append(row)
            fmt = state.output_format
            if fmt == "json":
                if out.suffix.casefold() == ".csv":
                    fmt = "csv"
                else:
                    fmt = "json"
            if fmt == "csv":
                text = views.render_payload({"favoritos": rows}, "csv")
            else:
                text = json.dumps(
                    {"favoritos": rows, "count": len(rows)}, ensure_ascii=False, indent=2
                )
            target = out.expanduser()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            return {"exportado": str(target), "count": len(rows), "formato": fmt}

        emit(run, state)
