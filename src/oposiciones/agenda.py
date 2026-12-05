"""Fechas del usuario: plazos de sus favoritos y exámenes de lo que sigue.

Solo lee el índice local y la base de datos del usuario: no hace peticiones (salvo refrescar
el índice si toca, como cualquier comando).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .db import Index, UserStore, refresh_states
from .ics import Evento
from .normalize import parse_date

AVISO_CIERRE = 3
AVISO_EXAMEN = 7


def fechas(index: Index, user: UserStore, hoy: date, dias: int) -> list[dict[str, Any]]:
    """Fechas futuras (hasta ``hoy + dias``) ordenadas: apertura y cierre de plazo de los
    favoritos y fecha de examen de los seguimientos."""
    hasta = hoy + timedelta(days=dias)
    eventos: list[dict[str, Any]] = []
    for favorito in user.list():
        record = index.get(favorito["referencia"])
        if record is None:
            continue
        record = refresh_states(record, hoy)
        enlace = (record.get("enlaces") or {}).get("info") or (record.get("enlaces") or {}).get("pdf")
        for plazo in record.get("plazos") or []:
            for tipo, campo in (("apertura", "inicio"), ("cierre", "fin")):
                cuando = parse_date(plazo.get(campo))
                if cuando is None or not hoy <= cuando <= hasta:
                    continue
                eventos.append({
                    "fecha": cuando.isoformat(),
                    "tipo": tipo,
                    "dias": (cuando - hoy).days,
                    "referencia": record["referencia"],
                    "titulo": record.get("titulo"),
                    "organismo": record.get("organismo"),
                    "url": enlace or None,
                    "origen": "favoritos",
                })
    for seguimiento in user.follows():
        for evento in user.events(seguimiento["referencia"]):
            cuando = parse_date(evento.get("fecha_examen"))
            if cuando is None or not hoy <= cuando <= hasta:
                continue
            eventos.append({
                "fecha": cuando.isoformat(),
                "tipo": "examen",
                "dias": (cuando - hoy).days,
                "referencia": seguimiento["referencia"],
                "titulo": seguimiento.get("titulo"),
                "organismo": None,
                "url": evento.get("url"),
                "evidencia": evento.get("examen_evidencia"),
                "origen": "seguir",
            })
    # Un mismo examen puede venir en varios anuncios (corrección, nueva fecha): uno por día,
    # preferiblemente el que trae la frase que lo justifica.
    unicos: dict[tuple[str, str, str], dict[str, Any]] = {}
    for evento in eventos:
        clave = (evento["fecha"], evento["tipo"], evento["referencia"])
        if clave not in unicos or (evento.get("evidencia") and not unicos[clave].get("evidencia")):
            unicos[clave] = evento
    return sorted(unicos.values(), key=lambda e: (e["fecha"], e["tipo"], e["referencia"]))


_TITULOS = {"apertura": "Abre plazo", "cierre": "Cierra plazo", "examen": "Examen"}


def a_ics(eventos: list[dict[str, Any]]) -> list[Evento]:
    resultado = []
    for e in eventos:
        nombre = e.get("titulo") or e["referencia"]
        descripcion = [f"Referencia: {e['referencia']}"]
        if e.get("organismo"):
            descripcion.append(f"Organismo: {e['organismo']}")
        if e.get("evidencia"):
            descripcion.append(f"Según el BOE: {e['evidencia']}")
        descripcion.append("Comprueba siempre la convocatoria oficial.")
        resultado.append(Evento(
            uid=f"{e['referencia']}-{e['tipo']}-{e['fecha']}@oposiciones-cli",
            fecha=date.fromisoformat(e["fecha"]),
            titulo=f"{_TITULOS[e['tipo']]}: {nombre}",
            descripcion="\n".join(descripcion),
            url=e.get("url"),
            aviso_dias={"cierre": AVISO_CIERRE, "examen": AVISO_EXAMEN}.get(e["tipo"]),
        ))
    return resultado
