"""Comandos de administración: doctor, sources, cache y actualización."""

from __future__ import annotations

import platform
from datetime import timedelta
from typing import Annotated, Any

import typer

from .. import config, package_version, sources
from ..errors import UpstreamError, UsageError
from ..normalize import today as today_madrid
from ..providers import boe
from ..runtime import emit, ensure_index, fail, state_of
from .common import apply_output


def _doctor_payload(state: Any, check: bool, audit: bool) -> dict[str, Any]:
    exists = state.index_path.is_file()
    index = state.index if exists else None
    payload: dict[str, Any] = {
        "version": package_version() or "dev",
        "python": platform.python_version(),
        "plataforma": platform.platform(),
        "cache_dir": str(state.cache.root),
        "data_dir": str(state.data_dir),
        "index_path": str(state.index_path),
        "index_existe": exists,
        "index_registros": index.count() if index is not None else 0,
        "index_ultima_sync": index.meta().get("last_sync_iso") if index is not None else None,
        "offline": state.offline,
    }
    try:
        import pypdf  # noqa: F401

        payload["pdf"] = True
    except ImportError:
        payload["pdf"] = False
    try:
        # El servidor usa la API de mcp 2.x; con mcp 1.x no arrancaría.
        import mcp.server.mcpserver  # noqa: F401

        payload["mcp"] = True
    except ImportError:
        payload["mcp"] = False

    if audit and index is not None:
        payload["auditoria"] = index.audit()

    if check:
        fuentes: dict[str, Any] = {}
        try:
            fetched = state.fetcher.get(
                config.PAG_BASE + "/empleopublico",
                source="pag_page",
                ttl=3600,
            )
            fuentes["pag"] = {"ok": True, "status": 200, "cached": fetched.cached}
        except Exception as exc:  # noqa: BLE001
            fuentes["pag"] = {"ok": False, "error": type(exc).__name__}
        try:
            # Los domingos no hay BOE: se comprueba el último día con sumario.
            dia = today_madrid()
            fetched = boe.fetch_sumario(state.fetcher, dia)
            for _ in range(3):
                if fetched is not None:
                    break
                dia -= timedelta(days=1)
                fetched = boe.fetch_sumario(state.fetcher, dia)
            if fetched is None:
                raise UpstreamError("el BOE no tiene sumario en los últimos días")
            sumario = boe.parse_sumario(fetched.body)
            fuentes["boe"] = {
                "ok": True,
                "fecha": dia.isoformat(),
                "items_2b": len(boe.items(sumario)),
                "cached": fetched.cached,
            }
        except Exception as exc:  # noqa: BLE001
            fuentes["boe"] = {"ok": False, "error": type(exc).__name__}
        payload["fuentes"] = fuentes
    return payload


def register(app: typer.Typer, cache_app: typer.Typer) -> None:
    @app.command("doctor")
    def doctor(
        ctx: typer.Context,
        check: Annotated[
            bool, typer.Option("--check", help="Comprueba las fuentes en vivo.")
        ] = False,
        audit: Annotated[
            bool, typer.Option("--audit", help="Revisa campos vacíos del índice.")
        ] = False,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Comprueba instalación, caché, índice y fuentes."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)
        emit(lambda: _doctor_payload(state, check, audit), state)

    @app.command("sources")
    def list_sources(
        ctx: typer.Context,
        check: Annotated[
            bool, typer.Option("--check", help="Comprueba el estado de las fuentes.")
        ] = False,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Lista las fuentes y su estado."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        def run():
            payload = {"sources": sources.describe()}
            if check:
                payload["doctor"] = _doctor_payload(state, check=True, audit=False).get(
                    "fuentes", {}
                )
            return payload

        emit(run, state)

    @app.command("actualizar")
    def actualizar(ctx: typer.Context) -> None:
        """Fuerza la descarga y reconstrucción del índice."""
        state = state_of(ctx)
        state.refresh = True

        def run():
            index = ensure_index(state)
            return {
                "actualizado": True,
                "registros": index.count(),
                "ultima_sync": index.meta().get("last_sync_iso"),
            }

        emit(run, state)

    @cache_app.command("info")
    def cache_info(
        ctx: typer.Context,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Muestra el contenido de la caché."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)

        def run():
            exists = state.index_path.is_file()
            index = state.index if exists else None
            return {
                "cache_dir": str(state.cache.root),
                "data_dir": str(state.data_dir),
                "entries": state.cache.entries(),
                "index": {
                    "path": str(state.index_path),
                    "existe": exists,
                    "registros": index.count() if index is not None else 0,
                    "ultima_sync": index.meta().get("last_sync_iso") if index is not None else None,
                },
            }

        emit(run, state)

    @cache_app.command("clear")
    def cache_clear(
        ctx: typer.Context,
        source: Annotated[
            str | None,
            typer.Option("--source", help="pag, boe_sumario, boe_doc, pdf, indice o all."),
        ] = None,
        yes: Annotated[bool, typer.Option("--yes", help="Confirma el borrado.")] = False,
    ) -> None:
        """Limpia la caché y, opcionalmente, el índice."""
        state = state_of(ctx)
        if not yes:
            fail(UsageError("para limpiar la caché usa --yes"))
        name = (source or "all").casefold()
        if name not in {"all", "pag", "boe_sumario", "boe_doc", "pdf", "indice"}:
            fail(
                UsageError(
                    "--source debe ser all, pag, boe_sumario, boe_doc, pdf o indice"
                )
            )

        def run():
            removed = 0
            if name == "indice":
                state.index_path.unlink(missing_ok=True)
                for suffix in ("-wal", "-shm"):
                    state.index_path.with_name(state.index_path.name + suffix).unlink(
                        missing_ok=True
                    )
            elif name == "all":
                removed = state.cache.clear()
                state.index_path.unlink(missing_ok=True)
            else:
                removed = state.cache.clear(name)
            return {"eliminados": removed, "source": name}

        emit(run, state)
