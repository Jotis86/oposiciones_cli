"""Próximos cierres de inscripción, agrupados por mes.

Se usa desde `abiertas --calendario`; `calendario` queda como alias oculto.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Annotated, Any

import typer

from ..niveles import Nivel
from ..normalize import today as today_madrid
from ..runtime import emit, ensure_index, state_of
from .common import apply_output, filtros_personales, source_info, tipo_filter, warn_grupo


def calendario_payload(
    state: Any,
    *,
    dias: int,
    comunidad: str | None,
    grupo: str | None,
    mi_nivel: Nivel | None,
    turno: str | None,
    incluir_bolsas: bool,
    limit: int,
    sin_grupo: bool = False,
) -> dict[str, Any]:
    index = ensure_index(state)
    today = today_madrid()
    warn_grupo(state, grupo)
    rows = index.calendar(
        dias=max(0, dias),
        comunidad=comunidad,
        grupo=grupo.upper() if grupo else None,
        mi_nivel=mi_nivel,
        turno=turno,
        sin_grupo=sin_grupo,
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
            "plazas_libres": row.get("plazas_libres"),
            "plazas_internas": row.get("plazas_internas"),
            "plazas_discapacidad": row.get("plazas_discapacidad"),
            "fuente": row.get("fuente"),
            "cierre_estimado": row.get("cierre_estimado"),
        }
        for row in rows
    ]
    months: dict[str, dict[str, int]] = defaultdict(lambda: {"cierres": 0, "plazas": 0})
    for event in events:
        month = (event["fecha"] or "")[:7]
        if not month:
            continue
        months[month]["cierres"] += 1
        months[month]["plazas"] += int(event.get("plazas") or 0)
    por_mes = [{"mes": month, **values} for month, values in sorted(months.items())]
    return {
        "desde": today.isoformat(),
        "hasta": (today + timedelta(days=max(0, dias))).isoformat(),
        "eventos": events,
        "por_mes": por_mes,
        "count": len(events),
        "source": source_info(index),
    }


def register(app: typer.Typer) -> None:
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
        nivel, turno_filtro = filtros_personales(
            state, mi_nivel, turno, sin_grupo=incluir_sin_grupo, grupo=grupo
        )
        emit(
            lambda: calendario_payload(
                state,
                dias=dias,
                comunidad=comunidad,
                grupo=grupo,
                mi_nivel=nivel,
                turno=turno_filtro,
                sin_grupo=incluir_sin_grupo,
                incluir_bolsas=incluir_bolsas,
                limit=limit,
            ),
            state,
        )

    app.command("calendario", hidden=True)(calendario)
