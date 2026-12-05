"""Calendario iCalendar (RFC 5545) con las fechas del usuario: plazos y exámenes.

Eventos de día completo. El UID es estable (referencia + tipo + fecha), así que al volver a
importar el fichero los calendarios actualizan los eventos en vez de duplicarlos.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

PRODID = "-//oposiciones-cli//agenda//ES"


@dataclass
class Evento:
    uid: str
    fecha: date
    titulo: str
    descripcion: str = ""
    url: str | None = None
    aviso_dias: int | None = None


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> list[str]:
    """Parte líneas de más de 75 octetos (RFC 5545, 3.1) sin romper caracteres UTF-8."""
    partes: list[str] = []
    actual = ""
    for char in line:
        limite = 75 if not partes else 74  # las continuaciones empiezan con un espacio
        if len((actual + char).encode("utf-8")) > limite:
            partes.append(actual)
            actual = char
        else:
            actual += char
    partes.append(actual)
    return [partes[0], *(" " + parte for parte in partes[1:])]


def calendario(eventos: list[Evento], nombre: str = "Oposiciones", ahora: datetime | None = None) -> str:
    stamp = (ahora or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ"
    )
    lineas = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(nombre)}",
        "X-WR-TIMEZONE:Europe/Madrid",
    ]
    for evento in sorted(eventos, key=lambda e: (e.fecha, e.uid)):
        lineas += [
            "BEGIN:VEVENT",
            f"UID:{evento.uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{evento.fecha.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(evento.fecha + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_escape(evento.titulo)}",
            "TRANSP:TRANSPARENT",
        ]
        if evento.descripcion:
            lineas.append(f"DESCRIPTION:{_escape(evento.descripcion)}")
        if evento.url:
            lineas.append(f"URL:{evento.url}")
        if evento.aviso_dias:
            lineas += [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{_escape(evento.titulo)}",
                f"TRIGGER:-P{evento.aviso_dias}D",
                "END:VALARM",
            ]
        lineas.append("END:VEVENT")
    lineas.append("END:VCALENDAR")
    return "\r\n".join(linea for raw in lineas for linea in _fold(raw)) + "\r\n"
