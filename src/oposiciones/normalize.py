"""Normalización de fechas, textos, plazas y grupos."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_SPACES = re.compile(r"\s+")
_GROUP_WORDS = (
    (re.compile(r"doctorado|licenciatura|grado universitario|ingenieria superior|arquitectura superior"), "A1"),
    (re.compile(
        r"diplomatura|diplomad[oa]|ingenieria tecnica|arquitectura tecnica|grado universitario|"
        r"ingenier[oa]s? tecnic[oa]s?|arquitect[oa]s? tecnic[oa]s?"
    ), "A2"),
    (re.compile(r"bachillerato|tecnico superior|tecnico auxiliar|formacion profesional de tecnico"), "C1"),
    (re.compile(r"educacion secundaria|eso\b|graduado en educacion secundaria|tecnico\b"), "C2"),
    (re.compile(r"educacion primaria|sin determinar|sin titulacion"), "SIN"),
)


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return _SPACES.sub(" ", str(value).replace("\r", " ").replace("\n", " ")).strip()


def strip_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value)
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


def norm(value: Any) -> str:
    text = strip_accents(clean_text(value).casefold())
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return _SPACES.sub(" ", text).strip()


def parse_date(value: Any) -> date | None:
    text = clean_text(value)
    if not text:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y%m%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return None


def iso_date(value: Any) -> str | None:
    parsed = parse_date(value)
    return parsed.isoformat() if parsed else None


def _madrid() -> ZoneInfo | None:
    try:
        return ZoneInfo("Europe/Madrid")
    except ZoneInfoNotFoundError:  # pragma: no cover - sistemas sin base de zonas
        return None


_TZ = _madrid()


def today() -> date:
    """Fecha de hoy en Europe/Madrid: los plazos de las convocatorias se publican en hora
    peninsular, aunque el equipo del usuario esté en otra zona."""
    if _TZ is None:  # pragma: no cover
        return date.today()
    return datetime.now(_TZ).date()


def add_days(value: date, days: int) -> date:
    return value + timedelta(days=days)


def days_between(finish: date, start: date | None = None) -> int:
    base = start or today()
    return (finish - base).days


def plazo_estado(inicio: date | None, fin: date | None, base: date | None = None) -> str:
    """Estado de un plazo. Es la misma regla que ``db.SQL_PLAZO_ABIERTO``: un plazo con
    fin y sin inicio se considera abierto hasta su fin."""
    ref = base or today()
    if inicio is None and fin is None:
        return "desconocido"
    if fin is not None and fin < ref:
        return "cerrado"
    if inicio is not None and inicio > ref:
        return "proximo"
    if fin is not None:
        return "abierto"
    return "desconocido"


def parse_plazas(
    text: Any,
    convocadas: Any = None,
    libres: Any = None,
    internas: Any = None,
    discapacidad_general: Any = None,
    discapacidad_intelectual: Any = None,
) -> dict[str, int | None]:
    def number(value: Any) -> int | None:
        cleaned = clean_text(value)
        match = re.search(r"\d+", cleaned)
        return int(match.group()) if match else None

    result = {
        "convocadas": number(convocadas),
        "libres": number(libres),
        "internas": number(internas),
        "discapacidad_general": number(discapacidad_general),
        "discapacidad_intelectual": number(discapacidad_intelectual),
    }
    raw = clean_text(text)
    patterns = {
        "convocadas": r"Convocadas:\s*(\d+)",
        "libres": r"Libres:\s*(\d+)",
        "internas": r"Internas:\s*(\d+)",
        "discapacidad_general": r"Discapacidad General:\s*(\d+)",
        "discapacidad_intelectual": r"Discapacidad Intelectual:\s*(\d+)",
    }
    for field, pattern in patterns.items():
        if result[field] is None:
            found = re.search(pattern, raw, re.IGNORECASE)
            result[field] = int(found.group(1)) if found else None
    return result


def group_code(nivel_titulacion: Any, grupo: Any = None, codigogrupo: Any = None) -> str | None:
    """Devuelve un grupo orientativo A1/A2/C1/C2/SIN.

    El PAG usa ``idniveltitulacion`` (1-5) y, a veces, ``codigogrupo`` (GP1, GP2...).
    No es una clasificación oficial: se documenta como orientativa.
    """
    level = clean_text(nivel_titulacion)
    by_level = {"1": "A1", "2": "A2", "3": "C1", "4": "C2", "5": "SIN"}
    if level in by_level:
        return by_level[level]

    code = clean_text(codigogrupo).upper()
    if code in {"GP1", "A1"}:
        return "A1"
    if code in {"GP2", "A2"}:
        return "A2"

    text = norm(f"{grupo or ''} {codigogrupo or ''}")
    by_words = group_from_titulacion(text)
    if by_words:
        return by_words
    match = re.search(r"\b(a1|a2|b|c1|c2)\b", text)
    return match.group(1).upper() if match else None


def group_from_titulacion(titulacion: Any) -> str | None:
    """Grupo orientativo solo a partir de palabras de titulación (nunca de un código suelto)."""
    text = norm(titulacion)
    for pattern, value in _GROUP_WORDS:
        if pattern.search(text):
            return value
    return None


def search_text(record: dict[str, Any]) -> str:
    fields = (
        "titulo",
        "descripcion",
        "organismo",
        "cuerpo",
        "grupo",
        "titulacion",
        "observaciones",
        "comunidad",
        "provincia",
        "ambito",
        "via",
        "seleccion",
    )
    servicios = (record.get("raw") or {}).get("servicios") or []
    return norm(" ".join([*(str(record.get(field) or "") for field in fields), *servicios]))


def paginate(items: list[Any], page: int, limit: int | None) -> list[Any]:
    if limit is None:
        limit = len(items)
    start = max(0, (page - 1) * limit)
    return items[start : start + limit]


def fuente_de(referencia: Any) -> str:
    """De dónde sale una ficha, por su referencia: ``BOE-A-…``, ``DOG-…``, ``CYL-…``, ``BOPV-…``, ``BOJA-…`` o el número del PAG."""
    prefijo = str(referencia or "").split("-")[0]
    return prefijo if prefijo in ("BOE", "DOG", "CYL", "BOPV", "BOJA") else "PAG"
