"""Servidor MCP (stdio) con herramientas de solo lectura.

Requiere el extra opcional ``mcp``. No escribe favoritos ni análisis: esas operaciones
se hacen desde la CLI.
"""

from __future__ import annotations

import sys
from datetime import timedelta
from typing import Any

from . import config
from .cache import Cache
from .db import grupo_filtro, refresh_states
from .errors import OposicionesError
from .normalize import today as today_madrid
from .providers import boe
from .providers.pag import compact
from .runtime import State, ensure_index

_STATE: State | None = None


def _state() -> State:
    global _STATE
    if _STATE is None:
        _STATE = State(
            cache=Cache(config.default_cache_dir()),
            data_dir=config.default_data_dir(),
        )
    return _STATE


def _safe(fn: Any) -> Any:
    try:
        return fn()
    except OposicionesError as error:
        return error.to_payload()
    except Exception as exc:  # noqa: BLE001
        return {"error": {"type": "internal", "message": type(exc).__name__}}


def _compact(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [compact(record) for record in records]


def _build() -> Any:
    try:
        from mcp.server.fastmcp import FastMCP as Server  # type: ignore[attr-defined]
    except ImportError:
        from mcp.server.mcpserver import MCPServer as Server  # type: ignore[attr-defined]

    server = Server("oposiciones")

    @server.tool()
    def oposiciones_nuevas(dias: int = 7, limite: int = 20) -> dict[str, Any]:
        """Convocatorias publicadas en los últimos días."""
        return _safe(
            lambda: _nuevas(dias, limite)
        )

    @server.tool()
    def oposiciones_buscar(
        texto: str | None = None,
        grupo: str | None = None,
        provincia: str | None = None,
        comunidad: str | None = None,
        organismo: str | None = None,
        abiertas: bool = False,
        limite: int = 20,
    ) -> dict[str, Any]:
        """Busca convocatorias por texto, grupo, provincia u organismo."""
        return _safe(
            lambda: _buscar(texto, grupo, provincia, comunidad, organismo, abiertas, limite)
        )

    @server.tool()
    def oposiciones_detalle(referencia: str) -> dict[str, Any]:
        """Ficha completa de una convocatoria."""
        return _safe(lambda: _detalle(referencia))

    @server.tool()
    def oposiciones_plazos(dias: int = 30, limite: int = 20) -> dict[str, Any]:
        """Convocatorias con inscripción abierta."""
        return _safe(lambda: _plazos(dias, limite))

    @server.tool()
    def oposiciones_calendario(dias: int = 90) -> dict[str, Any]:
        """Próximos cierres de inscripción agrupados por mes."""
        return _safe(lambda: _calendario(dias))

    @server.tool()
    def oposiciones_analizar(
        referencia: str | None = None, pdf_url: str | None = None
    ) -> dict[str, Any]:
        """Extrae requisitos de una convocatoria o de un PDF."""
        return _safe(lambda: _analizar(referencia, pdf_url))

    @server.tool()
    def oposiciones_comparar(a: str, b: str) -> dict[str, Any]:
        """Compara dos convocatorias campo a campo."""
        return _safe(lambda: _comparar(a, b))

    @server.tool()
    def oposiciones_stats(
        por: str = "comunidad",
        desde: str | None = None,
        hasta: str | None = None,
    ) -> dict[str, Any]:
        """Estadísticas de convocatorias y plazas."""
        return _safe(lambda: _stats(por, desde, hasta))

    @server.tool()
    def oposiciones_favoritos_listar() -> dict[str, Any]:
        """Lista los favoritos guardados, con su estado actual."""
        return _safe(lambda: _favoritos())

    return server


def _index() -> Any:
    return ensure_index(_state())


def _nuevas(dias: int, limite: int) -> dict[str, Any]:
    index = _index()
    end = today_madrid()
    start = end - timedelta(days=max(0, dias))
    records, total = index.search(
        desde=start.isoformat(),
        hasta=end.isoformat(),
        tipo="convocatoria",
        sort="fecha",
        limit=max(1, min(limite, 100)),
    )
    return {
        "convocatorias": _compact(records),
        "count": len(records),
        "total": total,
        "desde": start.isoformat(),
        "hasta": end.isoformat(),
    }


def _buscar(
    texto: str | None,
    grupo: str | None,
    provincia: str | None,
    comunidad: str | None,
    organismo: str | None,
    abiertas: bool,
    limite: int,
) -> dict[str, Any]:
    index = _index()
    records, total = index.search(
        texto=texto,
        grupo=grupo.upper() if grupo else None,
        provincia=provincia,
        comunidad=comunidad,
        organismo=organismo,
        abiertas=abiertas,
        tipo="convocatoria",
        limit=max(1, min(limite, 100)),
    )
    payload: dict[str, Any] = {
        "convocatorias": _compact(records),
        "count": len(records),
        "total": total,
    }
    aviso = grupo_filtro(grupo)[1]
    if aviso:
        payload["avisos"] = [aviso]
    return payload


def _detalle(referencia: str) -> dict[str, Any]:
    index = _index()
    record = index.get(referencia) or index.get_by_boe(referencia)
    if record is None:
        return {"error": {"type": "not_found", "message": referencia}}
    record = refresh_states(record)
    record.pop("raw", None)
    return record


def _plazos(dias: int, limite: int) -> dict[str, Any]:
    index = _index()
    rows = index.plazos(
        dias=max(0, dias),
        solo_abiertos=True,
        tipo="convocatoria",
        limit=max(1, min(limite, 100)),
    )
    return {"plazos": rows, "count": len(rows)}


def _calendario(dias: int) -> dict[str, Any]:
    index = _index()
    rows = index.calendar(dias=max(0, dias), tipo="convocatoria", limit=500)
    months: dict[str, int] = {}
    for row in rows:
        month = (row.get("fin") or "")[:7]
        if month:
            months[month] = months.get(month, 0) + 1
    return {
        "eventos": rows,
        "por_mes": [{"mes": key, "cierres": value} for key, value in sorted(months.items())],
        "count": len(rows),
    }


def _analizar(referencia: str | None, pdf_url: str | None) -> dict[str, Any]:
    from .commands.analizar import _from_record

    state = _state()
    if referencia:
        index = _index()
        record = index.get(referencia) or index.get_by_boe(referencia)
        if record is None:
            return {"error": {"type": "not_found", "message": referencia}}
        return _from_record(state, record, texto=False)
    if pdf_url:
        if boe.extract_boe_id(pdf_url):
            from .commands.analizar import _from_boe

            return _from_boe(state, boe.extract_boe_id(pdf_url) or "", texto=False)
        from .commands.common import pdf_cache_path
        from .providers import pdf as pdf_provider

        path = pdf_cache_path(state, pdf_url)
        state.fetcher.download_binary(pdf_url, path)
        payload = pdf_provider.analyze_pdf(path)
        payload["fuente"] = {"tipo": "pdf", "url": pdf_url, "ruta": str(path)}
        return payload
    return {"error": {"type": "usage", "message": "indica referencia o pdf_url"}}


def _comparar(a: str, b: str) -> dict[str, Any]:
    from .commands.comparar import _summary, _value

    index = _index()
    first = index.get(a) or index.get_by_boe(a)
    second = index.get(b) or index.get_by_boe(b)
    if first is None or second is None:
        return {"error": {"type": "not_found", "message": "alguna referencia no existe"}}
    first = refresh_states(first)
    second = refresh_states(second)
    fields = (
        "titulo",
        "organismo",
        "ambito",
        "comunidad",
        "provincia",
        "grupo_codigo",
        "cuerpo",
        "seleccion",
        "via",
        "plazas.convocadas",
        "fecha_publicacion",
        "cierre",
        "estado",
        "requisitos",
        "observaciones",
    )
    differences = [
        {"campo": field, "a": _value(first, field), "b": _value(second, field)}
        for field in fields
        if _value(first, field) != _value(second, field)
    ]
    return {
        "a": _summary(first),
        "b": _summary(second),
        "diferencias": differences,
        "count": len(differences),
    }


def _stats(por: str, desde: str | None, hasta: str | None) -> dict[str, Any]:
    index = _index()
    result = index.stats(por=por, desde=desde, hasta=hasta, tipo="convocatoria")
    return {"por": por, "periodo": {"desde": desde, "hasta": hasta}, **result}


def _favoritos() -> dict[str, Any]:
    state = _state()
    index = _index()
    rows = []
    for favorite in state.user.list():
        record = index.get(favorite["referencia"])
        row = {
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
                    "estado": record.get("estado"),
                    "cierre": record.get("cierre"),
                    "dias_restantes": record.get("dias_restantes"),
                }
            )
        rows.append(row)
    return {"favoritos": rows, "count": len(rows)}


def main() -> None:
    try:
        server = _build()
    except ImportError:
        print(
            "El servidor MCP requiere el extra opcional: " + config.MCP_INSTALL,
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    server.run()
