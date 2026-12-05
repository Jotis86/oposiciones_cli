"""Registro de comandos Typer."""

from __future__ import annotations

import typer

from . import (
    admin,
    analizar,
    buscar,
    calendario,
    comparar,
    detalle,
    favoritos,
    nuevas,
    plazos,
    seguir,
    stats,
)


def register(app: typer.Typer, cache_app: typer.Typer) -> None:
    nuevas.register(app)
    buscar.register(app)
    detalle.register(app)
    plazos.register(app)
    calendario.register(app)
    analizar.register(app)
    comparar.register(app)
    favoritos.register(app)
    seguir.register(app)
    stats.register(app)
    admin.register(app, cache_app)
