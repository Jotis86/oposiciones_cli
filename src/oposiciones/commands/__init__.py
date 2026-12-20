"""Registro de comandos Typer."""

from __future__ import annotations

import typer

from . import (
    admin,
    agenda,
    analizar,
    buscar,
    calendario,
    comparar,
    detalle,
    exportar,
    favoritos,
    nuevas,
    panel,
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
    agenda.register(app)
    panel.register(app)
    stats.register(app)
    exportar.register(app)
    admin.register(app, cache_app)
