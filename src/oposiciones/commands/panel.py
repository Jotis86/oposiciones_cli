"""`oposiciones hoy`: lo que te importa hoy en una sola orden (alias: panel)."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

import typer

from .. import agenda
from ..errors import UsageError
from ..normalize import parse_date
from ..normalize import today as today_madrid
from ..providers.pag import compact
from ..runtime import emit, ensure_index, fail, state_of
from .common import apply_output, filtros_personales, source_info, warn_grupo

AYUDA = (
    "Tu resumen del día: plazos de tus favoritos que abren o cierran pronto, próximos "
    "exámenes, novedades de lo que sigues y nuevas convocatorias abiertas que encajan contigo.\n\n"
    "Con --guardar recuerda --provincia, --comunidad, --grupo y --mi-nivel para las próximas "
    "veces. No consulta el BOE: para revisar lo que sigues, ejecuta antes `oposiciones seguir`."
)
PREFERENCIAS = ("provincia", "comunidad", "grupo", "mi_nivel")


def _panel(state: Any, dias: int, filtros: dict[str, str | None]) -> dict[str, Any]:
    index = ensure_index(state)
    hoy = today_madrid()
    nivel, _ = filtros_personales(state, filtros.get("mi_nivel"), None)
    warn_grupo(state, filtros.get("grupo"))
    fechas = agenda.fechas(index, state.user, hoy, max(dias, 365))
    plazos = [e for e in fechas if e["tipo"] != "examen" and e["dias"] <= dias]
    examenes = [e for e in fechas if e["tipo"] == "examen"]

    seguimientos = state.user.follows()
    desde_novedades = (hoy - timedelta(days=dias)).isoformat()
    novedades = []
    for seguimiento in seguimientos:
        for evento in state.user.events(seguimiento["referencia"]):
            if evento.get("fecha", "") >= desde_novedades:
                novedades.append({"referencia": seguimiento["referencia"],
                                  "convocatoria": seguimiento.get("titulo"), **evento})
    novedades.sort(key=lambda e: e["fecha"], reverse=True)
    sin_revisar = [
        s["referencia"] for s in seguimientos
        if (parse_date(s.get("revisado_hasta")) or hoy - timedelta(days=1)) < hoy
    ]
    if sin_revisar:
        state.warnings.append(
            f"{len(sin_revisar)} seguimiento(s) sin revisar hoy: ejecuta `oposiciones seguir` "
            "para buscar novedades en el BOE"
        )

    nuevas, total = index.search(
        desde=(hoy - timedelta(days=7)).isoformat(),
        hasta=hoy.isoformat(),
        abiertas=True,
        provincia=filtros.get("provincia"),
        comunidad=filtros.get("comunidad"),
        grupo=(filtros.get("grupo") or "").upper() or None,
        mi_nivel=nivel,
        tipo="convocatoria",
        sort="fecha",
        limit=10,
    )
    return {
        "panel": True,
        "fecha": hoy.isoformat(),
        "filtros": {k: v for k, v in filtros.items() if v},
        "plazos": plazos,
        "examenes": examenes,
        "novedades_seguimiento": novedades,
        "seguimientos": len(seguimientos),
        "nuevas": [compact(record) for record in nuevas],
        "nuevas_total": total,
        "source": source_info(index),
    }


def register(app: typer.Typer) -> None:
    def panel(
        ctx: typer.Context,
        en: Annotated[
            int | None,
            typer.Option(
                "--en", help="Plazos y novedades de los próximos/últimos N días (defecto 14)."
            ),
        ] = None,
        dias: Annotated[int | None, typer.Option("--dias", hidden=True)] = None,
        provincia: Annotated[
            str | None, typer.Option("--provincia", help="Provincia o comunidad.")
        ] = None,
        comunidad: Annotated[
            str | None, typer.Option("--comunidad", help="Comunidad autónoma.")
        ] = None,
        grupo: Annotated[
            str | None, typer.Option("--grupo", help="A1, A2, B, C1, C2 o SIN.")
        ] = None,
        mi_nivel: Annotated[
            str | None, typer.Option("--mi-nivel", help="Tu titulación más alta (orientativo).")
        ] = None,
        guardar: Annotated[
            bool, typer.Option("--guardar", help="Recuerda estos filtros para las próximas veces.")
        ] = False,
        olvidar: Annotated[
            bool, typer.Option("--olvidar", help="Borra los filtros guardados.")
        ] = False,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        state = state_of(ctx)
        apply_output(state, output_format, None, page)
        pedido = en if en is not None else dias
        dias = 14 if pedido is None else pedido
        if dias < 1:
            fail(UsageError("--en debe ser mayor que 0"))
        dados = {"provincia": provincia, "comunidad": comunidad, "grupo": grupo,
                 "mi_nivel": mi_nivel}

        def run() -> dict[str, Any]:
            if olvidar:
                state.user.set_preferences({clave: None for clave in PREFERENCIAS})
            guardadas = state.user.preferences()
            filtros = {k: dados[k] or guardadas.get(k) for k in PREFERENCIAS}
            if guardar:
                # Se valida antes de guardar: un nivel mal escrito no debe quedarse guardado.
                filtros_personales(state, filtros.get("mi_nivel"), None)
                state.user.set_preferences({k: dados[k] for k in PREFERENCIAS if dados[k]})
            return _panel(state, dias, filtros)

        emit(run, state)

    app.command("hoy", rich_help_panel="Mi espacio", help=AYUDA)(panel)
    app.command("panel", hidden=True)(panel)
