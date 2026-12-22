"""Servidor MCP (stdio) con herramientas de solo lectura.

Requiere el extra opcional ``mcp`` (versión 2.x). No escribe favoritos ni análisis: esas
operaciones se hacen desde la CLI.

Los errores se devuelven con ``isError: true``, con el error en ``structuredContent`` y el
mismo JSON como texto, para que el modelo lo lea aunque el cliente ignore el contenido
estructurado.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from datetime import timedelta
from typing import Any

from . import config, package_version
from .cache import Cache
from .db import grupo_filtro
from .errors import (
    IndexBuildingError,
    NotFoundError,
    OposicionesError,
    UpstreamError,
    UsageError,
)
from .niveles import AVISO_NIVEL, AVISO_SIN_GRUPO, Nivel, resolver_nivel, resolver_turno
from .normalize import iso_date
from .normalize import today as today_madrid
from .providers import boe
from .providers.pag import compact
from .runtime import State, cobertura_boe, ensure_index

_STATE: State | None = None
# Cobertura del BOE del índice que ha usado la herramienta en curso; ``_safe`` la añade al
# resultado para que el agente sepa si los datos están completos.
_COBERTURA: dict[str, Any] | None = None
# Primera vez: el índice se construye en otro hilo para no dejar al agente esperando 1-2 minutos.
_PREPARACION: dict[str, Any] = {"hilo": None, "error": None, "inicio": 0.0}
_PREPARACION_LOCK = threading.Lock()


def _state() -> State:
    global _STATE
    if _STATE is None:
        _STATE = State(
            cache=Cache(config.default_cache_dir()),
            data_dir=config.default_data_dir(),
        )
    return _STATE


_GRUPOS = {"A1", "A2", "B", "C1", "C2", "SIN"}


def _safe(fn: Any) -> Any:
    """Ejecuta una herramienta y devuelve su resultado o un error con el formato de la CLI.

    Los avisos (copia antigua del índice, grupo B...) que en la CLI salen por stderr se
    devuelven aquí en ``avisos``, porque el agente no ve stderr.
    """
    global _COBERTURA
    state = _state()
    state.warnings.clear()
    _COBERTURA = None
    try:
        result = fn()
    except OposicionesError as error:
        result = error.to_payload()
    except Exception as exc:  # noqa: BLE001
        result = {"error": {"type": "internal", "message": type(exc).__name__}}
    if state.warnings and isinstance(result, dict):
        result["avisos"] = list(dict.fromkeys(state.warnings))
    if _COBERTURA and isinstance(result, dict) and "error" not in result:
        result["cobertura_boe"] = _COBERTURA
    state.warnings.clear()
    _COBERTURA = None
    return result


def _grupo(grupo: str | None) -> str | None:
    if not grupo:
        return None
    code = grupo.upper()
    if code not in _GRUPOS:
        raise UsageError("grupo debe ser A1, A2, B, C1, C2 o SIN")
    aviso = grupo_filtro(code)[1]
    if aviso:
        _state().warnings.append(aviso)
    return code


def _personales(
    mi_nivel: str | None,
    turno: str | None,
    sin_grupo: bool = False,
    grupo: str | None = None,
) -> tuple[Nivel | None, str | None]:
    nivel = resolver_nivel(mi_nivel)
    turno_filtro = resolver_turno(turno)
    if nivel is not None:
        _state().warnings.append(AVISO_NIVEL)
    if sin_grupo and (nivel is not None or grupo):
        _state().warnings.append(AVISO_SIN_GRUPO)
    return nivel, turno_filtro


def _fecha(value: str | None, label: str) -> str | None:
    if not value:
        return None
    parsed = iso_date(value)
    if not parsed:
        raise UsageError(f"{label} debe ser una fecha ISO (YYYY-MM-DD)")
    return parsed


def _record(index: Any, referencia: str) -> dict[str, Any]:
    record = index.get(referencia) or index.get_by_boe(referencia)
    if record is None:
        raise NotFoundError(f"no hay ninguna convocatoria con referencia {referencia}")
    return record


def _compact(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [compact(record) for record in records]


def _respond(fn: Any) -> Any:
    """Resultado de una herramienta: el dict tal cual o, si es un error, un
    ``CallToolResult`` marcado con ``isError``."""
    from mcp.types import CallToolResult, TextContent

    result = _safe(fn)
    if isinstance(result, dict) and "error" in result:
        return CallToolResult(
            content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False))],
            structured_content=result,
            is_error=True,
        )
    return result


def _build() -> Any:
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("oposiciones", version=package_version() or "dev")

    @server.tool()
    def oposiciones_nuevas(dias: int = 7, limite: int = 20) -> dict[str, Any]:
        """Convocatorias publicadas en los últimos días."""
        return _respond(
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
        mi_nivel: str | None = None,
        turno: str | None = None,
        historico: bool = False,
        incluir_sin_grupo: bool = False,
    ) -> dict[str, Any]:
        """Busca convocatorias vigentes por texto, grupo, provincia u organismo. Con
        historico=True incluye también las cerradas y antiguas.

        mi_nivel (grado, master, diplomatura, tecnico-superior, bachillerato, tecnico, eso,
        sin-titulacion) deja solo las que encajan por nivel de titulación; es orientativo y
        no comprueba el título concreto. turno: libre, interna o discapacidad.
        incluir_sin_grupo=True añade, con grupo o mi_nivel, las convocatorias sin grupo
        conocido (muchas locales del BOE); grupo_origen dice de dónde sale el grupo.
        """
        return _respond(
            lambda: _buscar(
                texto, grupo, provincia, comunidad, organismo, abiertas, limite, mi_nivel, turno,
                historico, incluir_sin_grupo,
            )
        )

    @server.tool()
    def oposiciones_detalle(referencia: str) -> dict[str, Any]:
        """Ficha completa de una convocatoria."""
        return _respond(lambda: _detalle(referencia))

    @server.tool()
    def oposiciones_plazos(
        dias: int = 30,
        limite: int = 20,
        mi_nivel: str | None = None,
        turno: str | None = None,
        incluir_sin_grupo: bool = False,
    ) -> dict[str, Any]:
        """Convocatorias con inscripción abierta. mi_nivel, turno e incluir_sin_grupo como
        en buscar."""
        return _respond(lambda: _plazos(dias, limite, mi_nivel, turno, incluir_sin_grupo))

    @server.tool()
    def oposiciones_calendario(dias: int = 90) -> dict[str, Any]:
        """Próximos cierres de inscripción agrupados por mes."""
        return _respond(lambda: _calendario(dias))

    @server.tool()
    def oposiciones_analizar(
        referencia: str | None = None, pdf_url: str | None = None
    ) -> dict[str, Any]:
        """Extrae requisitos de una convocatoria o de un PDF."""
        return _respond(lambda: _analizar(referencia, pdf_url))

    @server.tool()
    def oposiciones_comparar(a: str, b: str) -> dict[str, Any]:
        """Compara dos convocatorias campo a campo."""
        return _respond(lambda: _comparar(a, b))

    @server.tool()
    def oposiciones_stats(
        por: str = "comunidad",
        desde: str | None = None,
        hasta: str | None = None,
    ) -> dict[str, Any]:
        """Estadísticas de convocatorias y plazas."""
        return _respond(lambda: _stats(por, desde, hasta))

    @server.tool()
    def oposiciones_seguimiento(referencia: str | None = None) -> dict[str, Any]:
        """Convocatorias que sigue el usuario y sus anuncios posteriores en el BOE (admitidos,
        examen, aprobados, nombramientos). Solo lee lo ya revisado con `oposiciones seguir`;
        no consulta el BOE. Sin referencia, lista los seguimientos."""
        return _respond(lambda: _seguimiento(referencia))

    @server.tool()
    def oposiciones_agenda(dias: int = 180) -> dict[str, Any]:
        """Próximas fechas del usuario: apertura y cierre de plazo de sus favoritos y exámenes
        de lo que sigue. Solo lectura."""
        return _respond(lambda: _agenda(dias))

    @server.tool()
    def oposiciones_favoritos_listar() -> dict[str, Any]:
        """Lista los favoritos guardados, con su estado actual."""
        return _respond(lambda: _favoritos())

    return server


def _preparar_indice(state: State) -> None:
    """Construye el índice en un hilo, con su propio estado: SQLite no comparte conexiones."""
    trabajo = State(cache=state.cache, data_dir=state.data_dir, timeout=state.timeout)
    try:
        ensure_index(trabajo)
    except OposicionesError as error:
        _PREPARACION["error"] = error.message
    except Exception as exc:  # noqa: BLE001
        _PREPARACION["error"] = type(exc).__name__


def _esperar_indice(state: State) -> None:
    """Sin índice: lo prepara en segundo plano y responde ya, en vez de bloquear 1-2 minutos.

    Vuelve si el hilo acaba de terminar bien. Lanza ``IndexBuildingError`` mientras trabaja
    y, si falló, el motivo (la siguiente llamada lo vuelve a intentar).
    """
    with _PREPARACION_LOCK:
        hilo = _PREPARACION["hilo"]
        if hilo is not None and not hilo.is_alive():
            _PREPARACION["hilo"] = None
            error, _PREPARACION["error"] = _PREPARACION["error"], None
            if error:
                raise UpstreamError(
                    f"no se pudo preparar el índice: {error}; vuelve a intentarlo"
                )
            return
        if hilo is None:
            hilo = threading.Thread(
                target=_preparar_indice, args=(state,), daemon=True, name="oposiciones-indice"
            )
            _PREPARACION["inicio"] = time.time()
            _PREPARACION["hilo"] = hilo
            hilo.start()
        transcurrido = int(time.time() - _PREPARACION["inicio"])
    raise IndexBuildingError(
        "Estoy preparando los datos por primera vez (convocatorias del PAG y los últimos "
        f"{config.BOE_DIAS_INICIAL} días del BOE); suele tardar 1-2 minutos. Vuelve a llamar a "
        "esta herramienta en un minuto. Después las consultas son instantáneas.",
        extra={"reintenta_en_segundos": 60, "transcurrido_segundos": transcurrido},
    )


def _index() -> Any:
    global _COBERTURA
    state = _state()
    if not state.offline:
        listo = state.index.exists and state.index.count() > 0
        if not listo:
            _esperar_indice(state)
    index = ensure_index(state)
    _COBERTURA = cobertura_boe(index)
    return index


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
    mi_nivel: str | None = None,
    turno: str | None = None,
    historico: bool = False,
    incluir_sin_grupo: bool = False,
) -> dict[str, Any]:
    code = _grupo(grupo)
    nivel, turno_filtro = _personales(mi_nivel, turno, incluir_sin_grupo, code)
    index = _index()
    records, total = index.search(
        texto=texto,
        grupo=code,
        provincia=provincia,
        comunidad=comunidad,
        organismo=organismo,
        abiertas=abiertas,
        vigentes=not historico,
        tipo="convocatoria",
        limit=max(1, min(limite, 100)),
        mi_nivel=nivel,
        turno=turno_filtro,
        sin_grupo=incluir_sin_grupo,
    )
    return {"convocatorias": _compact(records), "count": len(records), "total": total}


def _detalle(referencia: str) -> dict[str, Any]:
    record = _record(_index(), referencia)
    record.pop("raw", None)
    return record


def _plazos(
    dias: int,
    limite: int,
    mi_nivel: str | None = None,
    turno: str | None = None,
    incluir_sin_grupo: bool = False,
) -> dict[str, Any]:
    nivel, turno_filtro = _personales(mi_nivel, turno, incluir_sin_grupo)
    index = _index()
    rows = index.plazos(
        dias=max(0, dias),
        solo_abiertos=True,
        tipo="convocatoria",
        limit=max(1, min(limite, 100)),
        mi_nivel=nivel,
        turno=turno_filtro,
        sin_grupo=incluir_sin_grupo,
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
        return _from_record(state, _record(_index(), referencia), texto=False)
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
    raise UsageError("indica referencia o pdf_url")


def _comparar(a: str, b: str) -> dict[str, Any]:
    from .commands.comparar import _summary, _value

    index = _index()
    first = _record(index, a)
    second = _record(index, b)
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
    if por not in config.STATS_FIELDS:
        raise UsageError("por debe ser uno de: " + ", ".join(sorted(config.STATS_FIELDS)))
    desde = _fecha(desde, "desde")
    hasta = _fecha(hasta, "hasta")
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


def _agenda(dias: int) -> dict[str, Any]:
    from . import agenda

    if dias < 0:
        raise UsageError("dias no puede ser negativo")
    eventos = agenda.fechas(_index(), _state().user, today_madrid(), dias)
    return {"eventos": eventos, "count": len(eventos)}


def _seguimiento(referencia: str | None) -> dict[str, Any]:
    user = _state().user
    if not referencia:
        filas = user.follows()
        return {"seguimientos": filas, "count": len(filas)}
    seguimiento = user.get_follow(referencia)
    if seguimiento is None:
        raise NotFoundError(
            f"no sigues la convocatoria {referencia}; empieza con `oposiciones seguir "
            f"{referencia}`"
        )
    eventos = user.events(referencia)
    return {"seguimiento": seguimiento, "eventos": eventos, "count": len(eventos)}


def main() -> None:
    try:
        server = _build()
    except ImportError:
        print(
            "El servidor MCP requiere mcp 2.x (extra opcional): " + config.MCP_INSTALL,
            file=sys.stderr,
        )
        raise SystemExit(1) from None
    server.run()
