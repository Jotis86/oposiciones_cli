"""`oposiciones calendario`: próximos cierres de inscripción."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Annotated

import typer

from ..normalize import today as today_madrid
from ..runtime import emit, ensure_index, state_of
from .common import apply_output, source_info, tipo_filter, warn_grupo


def register(app: typer.Typer) -> None:
    @app.command("calendario")
    def calendario(
        ctx: typer.Context,
        dias: Annotated[
            int, typer.Option("--dias", help="Horizonte en días (por defecto 90).")
        ] = 90,
        comunidad: Annotated[
            str | None, typer.Option("--comunidad", help="Comunidad autónoma.")
        ] = None,
        grupo: Annotated[
            str | None, typer.Option("--grupo", help="A1, A2, B, C1, C2 o SIN.")
        ] = None,
        incluir_bolsas: Annotated[
            bool, typer.Option("--incluir-bolsas", help="Incluye bolsas de empleo.")
        ] = False,
        limit: Annotated[int, typer.Option("--limit", help="Máximo de eventos.")] = 500,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Agrupa los próximos cierres por mes."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        def run():
            index = ensure_index(state)
            today = today_madrid()
            warn_grupo(state, grupo)
            rows = index.calendar(
                dias=max(0, dias),
                comunidad=comunidad,
                grupo=grupo.upper() if grupo else None,
                tipo=tipo_filter(incluir_bolsas),
                limit=max(1, limit),
            )
            events = [
                {
                    "fecha": row.get("fin"),
                    "referencia": row.get("referencia"),
                    "titulo": row.get("titulo"),
                    "organismo": row.get("organismo"),
                    "comunidad": row.get("comunidad"),
                    "provincia": row.get("provincia"),
                    "grupo_codigo": row.get("grupo_codigo"),
                    "plazas": row.get("plazas"),
                }
                for row in rows
            ]
            months: dict[str, dict[str, int]] = defaultdict(
                lambda: {"cierres": 0, "plazas": 0}
            )
            for event in events:
                month = (event["fecha"] or "")[:7]
                if not month:
                    continue
                months[month]["cierres"] += 1
                months[month]["plazas"] += int(event.get("plazas") or 0)
            por_mes = [
                {"mes": month, **values}
                for month, values in sorted(months.items())
            ]
            return {
                "desde": today.isoformat(),
                "hasta": (today + timedelta(days=max(0, dias))).isoformat(),
                "eventos": events,
                "por_mes": por_mes,
                "count": len(events),
                "source": source_info(index),
            }

        emit(run, state)
