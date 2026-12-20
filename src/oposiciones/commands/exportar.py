"""`oposiciones exportar`: JSON estables para una web estática."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer

from .. import progreso, web
from ..normalize import parse_date, today
from ..runtime import State, cobertura_boe, emit, ensure_index, state_of
from .analizar import _from_record
from .common import apply_output, source_info, tipo_filter


def analizar_todas(
    state: State, records: list[dict[str, Any]]
) -> dict[str, dict[str, Any] | None]:
    """``analizar`` de cada ficha. Usa la caché: los anuncios del BOE ya se leyeron al
    actualizar y los PDF se guardan 7 días. Un fallo deja esa ficha sin análisis."""
    resultado: dict[str, dict[str, Any] | None] = {}
    fallos = 0
    sin_pdf = 0
    barra = progreso.Barra("Requisitos", len(records), "fichas")
    for n, record in enumerate(records):
        barra.avanza(n)
        ref = str(record["referencia"])
        try:
            resultado[ref] = _from_record(state, record, False)
        except ImportError:
            sin_pdf += 1
            resultado[ref] = None
        except Exception:  # noqa: BLE001 - una ficha no debe parar la exportación
            fallos += 1
            resultado[ref] = None
    barra.fin(f"{len(records) - fallos - sin_pdf} analizadas")
    if fallos:
        state.warnings.append(
            f"requisitos: {fallos} fichas sin análisis (sin documento o la fuente falló)"
        )
    if sin_pdf:
        state.warnings.append(
            f"requisitos: {sin_pdf} fichas con PDF no analizadas; instala el extra pdf"
        )
    return resultado


def register(app: typer.Typer) -> None:
    @app.command(
        "exportar",
        rich_help_panel="Avanzado",
        help=(
            "Exporta el índice a JSON para una web estática: meta.json, convocatorias.json "
            "e indice.json. No descarga nada si ya hay índice; ejecuta antes `actualizar`. "
            "--requisitos sí lee los anuncios del BOE y los PDF de las bases (con caché)."
        ),
    )
    def exportar(
        ctx: typer.Context,
        out: Annotated[
            Path, typer.Option("--out", "-o", help="Directorio de salida.")
        ] = Path("web-data"),
        historico: Annotated[
            bool,
            typer.Option(
                "--historico",
                help="Incluye convocatorias cerradas y antiguas (por defecto solo las vigentes).",
            ),
        ] = False,
        incluir_bolsas: Annotated[
            bool, typer.Option("--incluir-bolsas", help="Incluye bolsas de empleo.")
        ] = False,
        requisitos: Annotated[
            bool,
            typer.Option(
                "--requisitos",
                help="Añade a cada ficha lo que extrae `analizar` (titulación, tasa, "
                "requisitos, pruebas, temario).",
            ),
        ] = False,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
    ) -> None:
        """Escribe los ficheros y muestra un resumen de lo exportado."""
        state = state_of(ctx)
        apply_output(state, output_format, None, 1)

        def run():
            index = ensure_index(state)
            base = today()
            records = index.records(
                vigentes=not historico,
                tipo=tipo_filter(incluir_bolsas),
                base=base,
            )
            documentos = web.construir(
                records,
                fuente=source_info(index),
                cobertura_boe=cobertura_boe(index),
                vigentes=not historico,
                incluir_bolsas=incluir_bolsas,
                base=base,
                indice_actualizado=index.meta().get("last_sync_iso"),
                analisis=analizar_todas(state, records) if requisitos else None,
                # Semanas completas hasta la última actualización del índice, no hasta hoy:
                # con un índice de hace días la última semana saldría a medias.
                por_semana=web.publicadas_por_semana(
                    index.records(tipo=tipo_filter(incluir_bolsas), base=base),
                    base=parse_date((index.meta().get("last_sync_iso") or "")[:10]) or base,
                    desde=parse_date(index.boe_desde()),
                ),
            )
            ficheros = web.escribir(out, documentos)
            meta = documentos["meta.json"]
            return {
                "directorio": str(out.expanduser()),
                "schema_version": web.SCHEMA_VERSION,
                "indice_actualizado": meta["indice_actualizado"],
                "estados_a_fecha": meta["estados_a_fecha"],
                "convocatorias": meta["totales"]["convocatorias"],
                "seleccion": meta["seleccion"],
                "ficheros": ficheros,
                "cobertura_boe": meta["cobertura_boe"],
            }

        emit(run, state)
