"""`oposiciones` CLI. JSON en stdout; errores como {"error": {...}} en stderr.

Códigos de salida: 0 éxito, 1 interno, 2 uso, 4 no encontrado, 5 fuente no disponible,
7 API cambiada.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from . import config, package_version, views
from .cache import Cache
from .commands import register
from .errors import UsageError
from .runtime import State, fail

app = typer.Typer(
    name="oposiciones",
    help=(
        "Convocatorias de empleo público en España: PAG + BOE.\n\n"
        "Sin argumentos muestra un resumen y las órdenes más útiles. "
        "Salida JSON; tablas y texto con --format.\n\n"
        "Tiempos: las consultas usan los datos guardados en tu equipo y son instantáneas. "
        "Solo tardan la primera vez (1-2 min: descarga el PAG y lee la última semana del "
        "BOE) y `actualizar` (menos de 1 min con lo ya descargado; la primera vez que "
        "completa los 45 días del BOE, unos 8-10 min). Mientras, se ve una barra de "
        "progreso."
    ),
    epilog="Ocultos: sources, cache, mcp (siguen disponibles).",
    no_args_is_help=False,
    add_completion=True,
    invoke_without_command=True,
    pretty_exceptions_enable=False,
)
cache_app = typer.Typer(help="Consulta y limpia la caché local.", no_args_is_help=True)
app.add_typer(cache_app, name="cache", hidden=True)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(package_version() or "dev")
        raise typer.Exit()


@app.callback()
def _root(
    ctx: typer.Context,
    cache_dir: Annotated[
        Path | None,
        typer.Option(
            "--cache-dir",
            help="Directorio de caché (por defecto $OPOSICIONES_CACHE_DIR o ~/.cache/oposiciones-cli).",
        ),
    ] = None,
    data_dir: Annotated[
        Path | None,
        typer.Option(
            "--data-dir",
            help="Directorio de datos de usuario (favoritos y análisis).",
        ),
    ] = None,
    refresh: Annotated[
        bool, typer.Option("--refresh", help="Ignora la caché y vuelve a descargar.")
    ] = False,
    offline: Annotated[
        bool, typer.Option("--offline", help="No hace red; usa la caché aunque esté caducada.")
    ] = False,
    timeout: Annotated[
        float | None, typer.Option("--timeout", help="Timeout HTTP en segundos.")
    ] = None,
    output_format: Annotated[
        str | None,
        typer.Option("--format", help="json (defecto), table, text o csv."),
    ] = None,
    fields: Annotated[
        str | None,
        typer.Option("--fields", help="Columnas para --format table o csv, separadas por comas."),
    ] = None,
    no_color: Annotated[
        bool, typer.Option("--no-color", help="Sin color en las tablas.")
    ] = False,
    page: Annotated[
        int, typer.Option("--page", help="Página de resultados (empieza en 1).")
    ] = 1,
    version: Annotated[
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="Muestra la versión."),
    ] = False,
) -> None:
    if output_format is not None and output_format not in ("json", "table", "text", "csv"):
        fail(UsageError("--format debe ser json, table, text o csv"))
    if page < 1:
        fail(UsageError("--page debe ser mayor o igual que 1"))
    directory = (cache_dir or config.default_cache_dir()).expanduser()
    user_directory = (data_dir or config.default_data_dir()).expanduser()
    state = State(
        cache=Cache(directory),
        data_dir=user_directory,
        refresh=refresh,
        offline=offline,
        timeout=timeout or config.TIMEOUT_SECONDS,
        output_format=output_format or "json",
        fields=fields,
        color=not no_color,
        page=page,
    )
    ctx.obj = state
    if ctx.invoked_subcommand is None:
        typer.echo(views.dashboard(state))
        raise typer.Exit()


register(app, cache_app)


@app.command("mcp", hidden=True)
def mcp_command() -> None:
    """Inicia el servidor MCP (stdio). Requiere el extra mcp."""
    from .mcp import main as mcp_main

    mcp_main()


def main() -> None:
    app()
