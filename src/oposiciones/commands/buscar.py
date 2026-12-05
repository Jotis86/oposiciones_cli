"""`oposiciones buscar`: búsqueda por texto, grupo, provincia, organismo o especialidad."""

from __future__ import annotations

from typing import Annotated

import typer

from ..errors import UsageError
from ..runtime import emit, ensure_index, fail, state_of
from .common import (
    apply_output,
    filtros_personales,
    limit_offset,
    list_payload,
    parse_iso,
    source_info,
    tipo_filter,
    warn_grupo,
)

_GROUPS = {"A1", "A2", "B", "C1", "C2", "SIN"}
_SORTS = {"relevancia", "fecha", "fecha-asc", "cierre", "plazas", "titulo"}


def register(app: typer.Typer) -> None:
    @app.command("buscar", rich_help_panel="Consultar")
    def buscar(
        ctx: typer.Context,
        texto: Annotated[str | None, typer.Argument(help="Texto libre.")] = None,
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
        provincia: Annotated[
            str | None, typer.Option("--provincia", help="Provincia o comunidad.")
        ] = None,
        comunidad: Annotated[
            str | None, typer.Option("--comunidad", help="Comunidad autónoma.")
        ] = None,
        organismo: Annotated[
            str | None, typer.Option("--organismo", help="Organismo convocante.")
        ] = None,
        especialidad: Annotated[
            str | None, typer.Option("--especialidad", help="Especialidad o cuerpo.")
        ] = None,
        ambito: Annotated[
            str | None, typer.Option("--ambito", help="NACIONAL, AUTONÓMICO, LOCAL...")
        ] = None,
        tipo_personal: Annotated[
            str | None,
            typer.Option("--tipo-personal", help="Funcionario, laboral, estatutario..."),
        ] = None,
        via: Annotated[
            str | None, typer.Option("--via", help="Ingreso libre, promoción interna...")
        ] = None,
        abiertas: Annotated[
            bool, typer.Option("--abiertas", help="Solo inscripción abierta.")
        ] = False,
        historico: Annotated[
            bool,
            typer.Option(
                "--historico",
                help="Incluye convocatorias cerradas y antiguas (por defecto solo las vigentes).",
            ),
        ] = False,
        desde: Annotated[
            str | None, typer.Option("--desde", help="Publicación desde (YYYY-MM-DD).")
        ] = None,
        hasta: Annotated[
            str | None, typer.Option("--hasta", help="Publicación hasta (YYYY-MM-DD).")
        ] = None,
        plazas_min: Annotated[
            int | None, typer.Option("--plazas-min", help="Mínimo de plazas.")
        ] = None,
        plazas_max: Annotated[
            int | None, typer.Option("--plazas-max", help="Máximo de plazas.")
        ] = None,
        incluir_bolsas: Annotated[
            bool, typer.Option("--incluir-bolsas", help="Incluye bolsas de empleo.")
        ] = False,
        sort: Annotated[
            str, typer.Option("--sort", help="relevancia, fecha, cierre, plazas o titulo.")
        ] = "relevancia",
        limit: Annotated[int, typer.Option("--limit", help="Máximo de resultados.")] = 20,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Busca convocatorias con filtros combinables."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)
        if grupo and grupo.upper() not in _GROUPS:
            fail(UsageError("--grupo debe ser A1, A2, B, C1, C2 o SIN"))
        if sort not in _SORTS:
            fail(
                UsageError("--sort debe ser relevancia, fecha, fecha-asc, cierre, plazas o titulo")
            )
        if limit < 1:
            fail(UsageError("--limit debe ser mayor que 0"))

        nivel, turno_filtro = filtros_personales(
            state, mi_nivel, turno, sin_grupo=incluir_sin_grupo, grupo=grupo
        )

        def run():
            index = ensure_index(state)
            warn_grupo(state, grupo)
            records, total = index.search(
                texto=texto,
                grupo=grupo.upper() if grupo else None,
                mi_nivel=nivel,
                turno=turno_filtro,
                sin_grupo=incluir_sin_grupo,
                provincia=provincia,
                comunidad=comunidad,
                organismo=organismo,
                especialidad=especialidad,
                ambito=ambito,
                tipo_personal=tipo_personal,
                via=via,
                abiertas=abiertas,
                vigentes=not historico,
                desde=parse_iso(desde, "--desde"),
                hasta=parse_iso(hasta, "--hasta"),
                plazas_min=plazas_min,
                plazas_max=plazas_max,
                tipo=tipo_filter(incluir_bolsas),
                sort=sort,
                limit=limit,
                offset=limit_offset(state, limit),
            )
            return list_payload(
                records,
                total,
                state=state,
                source=source_info(index),
                extra={
                    "filtros": {
                        "texto": texto,
                        "grupo": grupo.upper() if grupo else None,
                        "provincia": provincia,
                        "comunidad": comunidad,
                        "organismo": organismo,
                        "especialidad": especialidad,
                        "abiertas": abiertas,
                        "vigentes": not historico,
                        "desde": desde,
                        "hasta": hasta,
                        "mi_nivel": nivel.nombre if nivel else None,
                        "incluir_sin_grupo": incluir_sin_grupo,
                        "turno": turno_filtro,
                    }
                },
            )

        emit(run, state)
