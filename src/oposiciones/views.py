"""Tablas, texto y CSV. El JSON sigue siendo el formato por defecto."""

from __future__ import annotations

import csv
import io
import json
import shutil
import time
from datetime import timedelta
from typing import Any

from . import config, output
from .normalize import clean_text, parse_date
from .normalize import today as today_madrid

_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"


def _plain(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "sí" if value else "no"
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return ", ".join(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return clean_text(str(value))


def _value(row: dict[str, Any], field: str) -> Any:
    current: Any = row
    for part in field.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def _rows(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    if isinstance(payload, list):
        rows = [row for row in payload if isinstance(row, dict)]
        return rows, list(rows[0].keys()) if rows else []
    if not isinstance(payload, dict):
        return [], []

    for key in (
        "convocatorias",
        "plazos",
        "favoritos",
        "eventos",
        "novedades",
        "seguimientos",
        "filas",
        "resultados",
        "entries",
    ):
        value = payload.get(key)
        if isinstance(value, list) and value and isinstance(value[0], dict):
            return value, list(value[0].keys())
    return [], []


def _parse_fields(fields: str | None) -> list[str] | None:
    if not fields:
        return None
    return [part.strip() for part in fields.split(",") if part.strip()]


def _default_columns(row: dict[str, Any]) -> list[str]:
    if "campo" in row and "a" in row and "b" in row:
        return ["campo", "a", "b"]
    if "tipo" in row and "dias" in row and "fecha" in row:
        # Fechas de `agenda`.
        return ["fecha", "dias", "tipo", "referencia", "titulo"]
    if "tipos" in row and "boe_id" in row:
        # Anuncios de `seguir`.
        columnas = ["fecha", "referencia"] if "referencia" in row else ["fecha"]
        return [*columnas, "tipos", "titulo", "fecha_examen", "boe_id"]
    if "revisado_hasta" in row and "boe_id" in row:
        return ["referencia", "titulo", "ambito", "eventos", "ultimo_evento", "revisado_hasta"]
    if "clave" in row and "convocatorias" in row:
        return ["clave", "convocatorias", "plazas"]
    if "fin" in row and "inicio" in row:
        return [
            "referencia",
            "titulo",
            "organismo",
            "comunidad",
            "inicio",
            "fin",
            "dias_restantes",
            "plazas",
        ]
    if "fecha" in row and "referencia" in row:
        return [
            "fecha",
            "referencia",
            "titulo",
            "organismo",
            "comunidad",
            "grupo_codigo",
            "plazas",
        ]
    if "nota" in row and "tags" in row and "referencia" in row:
        return [
            "referencia",
            "titulo",
            "organismo",
            "comunidad",
            "plazas",
            "cierre",
            "estado",
            "nota",
            "tags",
        ]
    if "source" in row and "age_seconds" in row:
        return ["source", "url", "fetched_at", "age_seconds", "size"]
    if "referencia" in row:
        return [
            "referencia",
            "fecha_publicacion",
            "titulo",
            "organismo",
            "comunidad",
            "grupo_codigo",
            "plazas",
            "cierre",
            "estado",
        ]
    return list(row.keys())


_MAX_WIDTHS = {
    "titulo": 48,
    "descripcion": 48,
    "organismo": 34,
    "clave": 30,
    "a": 40,
    "b": 40,
}


def _table(rows: list[dict[str, Any]], fields: str | None, color: bool) -> str:
    if not rows:
        return "Sin resultados."
    columns = _parse_fields(fields) or _default_columns(rows[0])
    values = [[_plain(_value(row, column)) for column in columns] for row in rows]
    widths = [len(column) for column in columns]
    for row in values:
        for index, value in enumerate(row):
            widths[index] = max(widths[index], len(value))
    widths = [
        min(width, _MAX_WIDTHS.get(column, 120))
        for width, column in zip(widths, columns, strict=False)
    ]

    def fit(value: str, width: int) -> str:
        if len(value) <= width:
            return value.ljust(width)
        return value[: max(1, width - 1)] + "…"

    header = "  ".join(fit(column, widths[index]) for index, column in enumerate(columns))
    lines = []
    if color:
        lines.append(_BOLD + header + _RESET)
        lines.append(_DIM + "  ".join("-" * width for width in widths) + _RESET)
    else:
        lines.append(header)
        lines.append("  ".join("-" * width for width in widths))
    for row in values:
        line = "  ".join(fit(value, widths[index]) for index, value in enumerate(row))
        lines.append(line.rstrip())
    return "\n".join(lines)


def _csv(rows: list[dict[str, Any]], fields: str | None) -> str:
    columns = _parse_fields(fields) or (list(rows[0].keys()) if rows else [])
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_plain(_value(row, column)) for column in columns])
    return buffer.getvalue().rstrip("\n")


def _text_detail(payload: dict[str, Any]) -> str:
    if "referencia" in payload:
        lines = []
        title = payload.get("titulo") or payload.get("descripcion") or "Convocatoria"
        lines.append(f"{title}")
        lines.append("=" * min(len(title), 90))
        labels = (
            ("referencia", "Referencia"),
            ("organismo", "Organismo"),
            ("ambito", "Ámbito"),
            ("comunidad", "Comunidad"),
            ("provincia", "Provincia"),
            ("grupo_codigo", "Grupo"),
            ("cuerpo", "Cuerpo"),
            ("seleccion", "Selección"),
            ("via", "Vía"),
            ("fecha_publicacion", "Publicación"),
            ("estado", "Estado"),
            ("cierre", "Cierre"),
            ("dias_restantes", "Días restantes"),
        )
        for key, label in labels:
            value = payload.get(key)
            if value not in (None, ""):
                lines.append(f"{label:16}: {_plain(value)}")
        plazas = payload.get("plazas") or {}
        if plazas:
            lines.append(
                "Plazas          : "
                + ", ".join(f"{key}={value}" for key, value in plazas.items())
            )
        for plazo in payload.get("plazos") or []:
            lines.append(
                f"Plazo           : {plazo.get('inicio') or '?'} → "
                f"{plazo.get('fin') or '?'} ({plazo.get('estado')})"
            )
        for key, label in (("requisitos", "Requisitos"), ("observaciones", "Observaciones")):
            value = payload.get(key)
            if value:
                lines.append(f"{label:16}: {_plain(value)}")
        enlaces = payload.get("enlaces") or {}
        for key, value in enlaces.items():
            if value:
                lines.append(f"{key:16}: {value}")
        return "\n".join(lines)
    return output.render(payload)


def _boe_detail(payload: dict[str, Any]) -> str:
    document = payload.get("boe") or {}
    title = document.get("titulo") or document.get("boe_id") or "Documento del BOE"
    lines = [title, "=" * min(len(title), 90)]
    for key, label in (
        ("boe_id", "Identificador"),
        ("organismo", "Organismo"),
        ("fecha_disposicion", "Disposición"),
        ("fecha_publicacion", "Publicación"),
        ("url_html", "HTML"),
        ("url_pdf", "PDF"),
    ):
        value = document.get(key)
        if value:
            lines.append(f"{label:16}: {value}")
    for note in document.get("notas") or []:
        lines.append(f"Nota            : {note}")
    text = document.get("texto")
    if text:
        lines.append("")
        lines.append(text)
    return "\n".join(lines)


def _corto(value: Any, width: int) -> str:
    text = _plain(value)
    return text if len(text) <= width else text[: width - 1] + "…"


def panel_text(payload: dict[str, Any]) -> str:
    """Panel del día en texto: secciones cortas, una línea por elemento."""
    lineas = [f"Panel de oposiciones · {payload.get('fecha')}"]
    filtros = payload.get("filtros") or {}
    if filtros:
        lineas.append("Filtros: " + ", ".join(f"{k}={v}" for k, v in filtros.items()))
    secciones = [
        ("Plazos de tus favoritos", payload.get("plazos") or [],
         lambda e: f"{e['fecha']} (en {e['dias']} d) "
                   f"{'Cierra' if e['tipo'] == 'cierre' else 'Abre'} · "
                   f"{_corto(e.get('titulo'), 60)} [{e['referencia']}]",
         "ninguno en estas fechas (añade con `oposiciones favoritos add REF`)"),
        ("Próximos exámenes", payload.get("examenes") or [],
         lambda e: f"{e['fecha']} (en {e['dias']} d) · {_corto(e.get('titulo'), 60)} "
                   f"[{e['referencia']}]",
         "ninguno conocido (sigue convocatorias con `oposiciones seguir REF`)"),
        ("Novedades de lo que sigues", payload.get("novedades_seguimiento") or [],
         lambda e: f"{e['fecha']} · {_plain(e.get('tipos'))} · "
                   f"{_corto(e.get('convocatoria'), 50)} [{e['referencia']}]",
         f"ninguna (sigues {payload.get('seguimientos', 0)})"),
        ("Nuevas convocatorias abiertas (7 días)", payload.get("nuevas") or [],
         lambda c: f"{c['referencia']} · {_corto(c.get('titulo'), 50)} · "
                   f"{_corto(c.get('organismo'), 35)} · cierra {c.get('cierre') or '?'}",
         "ninguna con tus filtros"),
    ]
    for titulo, elementos, linea, vacio in secciones:
        lineas += ["", f"{titulo}:"]
        lineas += [f"  {linea(e)}" for e in elementos] or [f"  {vacio}"]
    extra = (payload.get("nuevas_total") or 0) - len(payload.get("nuevas") or [])
    if extra > 0:
        lineas.append(f"  … y {extra} más (usa `oposiciones buscar --abiertas` con tus filtros)")
    return "\n".join(lineas)


def _es_estado(payload: Any) -> bool:
    return isinstance(payload, dict) and "index_existe" in payload and "cobertura_boe" in payload


def estado_text(payload: dict[str, Any]) -> str:
    """Salida de `estado` para humanos: secciones cortas en lugar del JSON."""
    def si_no(value: Any) -> str:
        return "sí" if value else "no"

    lineas = [f"oposiciones-cli {payload.get('version')} · Python {payload.get('python')}"]
    lineas += ["", "Índice:"]
    if payload.get("index_existe"):
        lineas.append(f"  {_miles(payload.get('index_registros') or 0)} convocatorias")
        lineas.append(f"  última actualización: {payload.get('index_ultima_sync') or '?'}")
    else:
        lineas.append("  no existe todavía (`oposiciones nuevas` lo crea)")
    lineas.append(f"  ruta: {payload.get('index_path')}")

    lineas += ["", "BOE:"]
    lineas.append(f"  cobertura: {payload.get('cobertura_boe')}")
    if payload.get("boe_desde"):
        lineas.append(f"  desde: {payload['boe_desde']}")

    diaria = payload.get("actualizacion_diaria") or {}
    calidad = payload.get("calidad_boe")
    if calidad:
        total = calidad.get("fichas") or 0
        lineas.append(
            f"  calidad: de {total} fichas, {calidad.get('sin_plazas', 0)} sin plazas, "
            f"{calidad.get('sin_plazo', 0)} sin plazo; locales: "
            f"{calidad.get('locales_sin_organismo', 0)} sin organismo, "
            f"{calidad.get('locales_sin_provincia', 0)} sin provincia"
        )
        for alerta in calidad.get("alertas") or []:
            lineas.append(f"  ALERTA: {alerta}")
        dudosos = calidad.get("descartes_dudosos") or []
        if dudosos:
            lineas.append("  descartados que parecen convocatorias (revísalos):")
            lineas += [f"    {d['boe_id']}: {_corto(d.get('titulo'), 90)}" for d in dudosos]

    lineas += ["", "Actualización diaria:"]
    if diaria.get("programado"):
        lineas.append(f"  programada a las {diaria.get('hora')}")
    else:
        lineas.append("  no programada (`oposiciones actualizar --programar`)")

    lineas += ["", "Instalación:"]
    lineas.append(f"  caché: {payload.get('cache_dir')}")
    lineas.append(f"  datos: {payload.get('data_dir')}")
    lineas.append(f"  extras: pdf {si_no(payload.get('pdf'))}, mcp {si_no(payload.get('mcp'))}")
    if payload.get("offline"):
        lineas.append("  modo offline")

    auditoria = payload.get("auditoria") or {}
    if auditoria:
        lineas += ["", "Campos vacíos en el índice:"]
        ancho = max(len(campo) for campo in auditoria)
        for campo, datos in auditoria.items():
            lineas.append(
                f"  {campo:{ancho}}  {_miles(datos.get('vacios') or 0):>7}  "
                f"({str(datos.get('porcentaje')).replace('.', ',')} %)"
            )

    fuentes = payload.get("fuentes") or {}
    if fuentes:
        lineas += ["", "Fuentes en vivo:"]
        for nombre, datos in fuentes.items():
            if datos.get("ok"):
                detalle = "ok" + (" (caché)" if datos.get("cached") else "")
                if datos.get("fecha"):
                    detalle += f" · sumario del {datos['fecha']}, {datos.get('items_2b')} anuncios"
            else:
                detalle = f"FALLA ({datos.get('error')})"
            lineas.append(f"  {nombre.upper()}: {detalle}")
    return "\n".join(lineas)


def render_payload(
    payload: Any,
    fmt: str = "json",
    fields: str | None = None,
    color: bool = True,
    page: int = 1,
) -> str:
    if fmt == "json":
        return output.render(payload)
    if fmt in ("text", "table") and isinstance(payload, dict) and payload.get("panel"):
        return panel_text(payload)
    if fmt in ("text", "table") and _es_estado(payload):
        return estado_text(payload)
    if fmt == "csv":
        rows, _ = _rows(payload)
        return _csv(rows, fields)
    if fmt == "table":
        rows, _ = _rows(payload)
        if rows:
            return _table(rows, fields, color)
        if isinstance(payload, dict) and any(
            key in payload
            for key in (
                "convocatorias", "plazos", "favoritos", "eventos", "novedades", "seguimientos",
                "filas",
            )
        ):
            return "Sin resultados."
        if isinstance(payload, dict) and payload.get("referencia"):
            return _text_detail(payload)
        return _plain(payload) if not isinstance(payload, dict) else output.render(payload)
    if fmt == "text":
        if isinstance(payload, dict) and payload.get("referencia"):
            return _text_detail(payload)
        if isinstance(payload, dict) and "boe" in payload:
            return _boe_detail(payload)
        rows, _ = _rows(payload)
        if rows:
            return _table(rows, fields, color)
        return output.render(payload)
    return output.render(payload)


def _miles(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def dashboard(state: Any) -> str:
    """Pantalla de inicio: qué hay, qué falta y qué puede hacer el usuario."""
    lines = ["oposiciones - convocatorias de empleo público", "=" * 45, ""]
    index_path: Any = getattr(state, "index_path", None)
    hay_indice = index_path.is_file() if hasattr(index_path, "is_file") else True
    index = getattr(state, "index", None) if hay_indice else None
    if index is None or index.count() == 0:
        lines.extend([
            "Todavía no hay datos en este equipo.",
            "",
            "Primera carga rápida (última semana del BOE, 1-2 min):",
            "  oposiciones nuevas",
            "",
            "Histórico completo (45 días del BOE, 8-10 min la primera vez):",
            "  oposiciones actualizar",
            "",
            "Mientras descarga se ve una barra de progreso. Después las consultas son",
            "instantáneas y 'oposiciones' mostrará el resumen y los comandos.",
        ])
        return "\n".join(lines)

    hoy = today_madrid()
    buscar = getattr(index, "search", None)
    abiertas = (
        buscar(abiertas=True, tipo="convocatoria", limit=1)[1] if callable(buscar) else 0
    )
    nuevas = (
        buscar(
            desde=(hoy - timedelta(days=7)).isoformat(), tipo="convocatoria", limit=1
        )[1]
        if callable(buscar)
        else 0
    )
    lines.append(
        f"Índice: {_miles(index.count())} convocatorias · {_miles(abiertas)} abiertas · "
        f"{_miles(nuevas)} nuevas esta semana"
    )

    boe_desde = getattr(index, "boe_desde", None)
    desde = parse_date(boe_desde()) if callable(boe_desde) else None
    if desde is None:
        lines.append("Cobertura BOE: ninguna todavía. `oposiciones actualizar` la carga.")
    else:
        dias = max(0, (hoy - desde).days)
        etiqueta = "completa" if dias >= config.BOE_DIAS else f"{dias} de {config.BOE_DIAS} días"
        lines.append(f"Cobertura BOE: {etiqueta} (desde {desde.isoformat()})")
        if dias < config.BOE_DIAS:
            lines.append("  Para completarla: oposiciones actualizar")

    last = index.meta().get("last_sync_iso")
    if last:
        lines.append(f"Datos actualizados: {last[:16].replace('T', ' ')}")
    last_sync_ts = getattr(index, "last_sync_ts", None)
    last_ts = last_sync_ts() if callable(last_sync_ts) else 0
    if not last_ts or time.time() - last_ts > config.TTL_INDEX:
        lines.append("  Para ponerlos al día: oposiciones actualizar")
    lines.append("")

    lines.extend([
        "Consultar:",
        "  oposiciones nuevas              lo publicado esta semana",
        "  oposiciones buscar \"policía\"    buscar por texto, provincia, grupo…",
        "  oposiciones abiertas            inscripciones abiertas",
        "  oposiciones ver REF             ficha: 223601 (PAG) o BOE-A-... (BOE)",
        "  (REF es el campo 'referencia' de cada resultado)",
        "",
        "Tus cosas:",
        "  oposiciones hoy                 resumen del día",
        "  oposiciones agenda              tus fechas y calendario .ics",
        "  oposiciones favoritos           convocatorias guardadas",
        "  oposiciones seguir REF          avisos posteriores del BOE",
        "",
        "Datos:",
        "  oposiciones actualizar          pone los datos al día (<1 min)",
        "  oposiciones estado              cobertura y salud del índice",
        "",
        "Más: analizar, comparar, estadisticas. Ocultos: sources, cache, mcp.",
        "Ayuda: oposiciones --help",
    ])
    return "\n".join(lines)


def terminal_width() -> int:
    return shutil.get_terminal_size((100, 24)).columns
