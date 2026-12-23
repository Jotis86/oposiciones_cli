"""Convocatorias de los últimos meses que tiene sentido seguir en el BOE, abiertas o cerradas.

Sirve para encontrar una por su nombre cuando ya no está entre las abiertas («¿cómo va la mía?»).
Sale del sumario de cada día: referencia, título, organismo y fecha. Solo se abren los pocos anuncios
cuyo título habla de varios cuerpos sin decir siempre cuáles, para poder encontrarlos por su nombre.
No están las de ayuntamientos y universidades: el BOE casi nunca publica nada más sobre ellas.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from . import progreso
from .errors import OposicionesError
from .http import Fetcher
from .providers import boe, boe_convocatorias

# Más de lo que suele tardar un proceso del Estado, de la convocatoria a los nombramientos.
DIAS = 540
# El BOE no responde: no se insiste con los días que quedan.
_MAX_FALLOS_SEGUIDOS = 5

_CONVOCA = re.compile(r"\bconvocan?\b", re.IGNORECASE)
_PROCESO = re.compile(
    r"procesos? selectivos?|pruebas selectivas|\bingreso\b|\bacceso\b|\boposici[oó]n\b|"
    r"concurso[- ]oposici[oó]n",
    re.IGNORECASE,
)
_NO = re.compile(
    r"corrig|correcci[oó]n de errores|se modifica|admitid|aprobad|libre designaci[oó]n|"
    r"provisi[oó]n de puestos?|concurso (?:general|espec[ií]fico|unitario|de traslados?)|"
    r"cuerpos docentes universitarios",
    re.IGNORECASE,
)
_VARIOS_CUERPOS = re.compile(r"\b(?:cuerpos|escalas)\b", re.IGNORECASE)
_SIN_SEGUIMIENTO = re.compile(r"universidad|administraci[oó]n local", re.IGNORECASE)


def es_seguible(item: dict[str, Any]) -> bool:
    titulo = str(item.get("titulo") or "")
    return bool(
        _CONVOCA.search(titulo)
        and _PROCESO.search(titulo)
        and not _NO.search(titulo)
        and not _SIN_SEGUIMIENTO.search(str(item.get("departamento") or ""))
    )


def _cuerpos(fetcher: Fetcher, item: dict[str, Any]) -> dict[str, str]:
    """Los cuerpos de un anuncio como «Cuerpos de la Administración General del Estado»."""
    if not _VARIOS_CUERPOS.search(str(item["titulo"])):
        return {}
    try:
        documento = boe.fetch_document(fetcher, item["boe_id"])
    except OposicionesError:
        return {}  # se sigue encontrando por el título
    cuerpos = boe_convocatorias.cuerpos_de_tablas(documento.get("tablas") or [])
    return {"cuerpos": "; ".join(cuerpos)} if cuerpos else {}


def listar(fetcher: Fetcher, base: date, dias: int = DIAS) -> tuple[list[dict[str, Any]], list[str]]:
    """Las seguibles de los últimos ``dias``, de la más reciente a la más antigua, y los avisos."""
    salida: list[dict[str, Any]] = []
    fallos = seguidos = 0
    barra = progreso.Barra("Convocatorias pasadas", dias, "días")
    for n in range(dias):
        barra.avanza(n)
        dia = base - timedelta(days=n)
        if dia.weekday() == 6:  # domingo: no hay BOE
            continue
        try:
            fetched = boe.fetch_sumario(fetcher, dia)
            items = boe.items(boe.parse_sumario(fetched.body)) if fetched is not None else []
        except OposicionesError:
            fallos, seguidos = fallos + 1, seguidos + 1
            if seguidos >= _MAX_FALLOS_SEGUIDOS:
                break
            continue
        seguidos = 0
        salida.extend(
            {
                "referencia": item["boe_id"],
                "titulo": item["titulo"],
                "organismo": item["departamento"],
                "fecha": dia.isoformat(),
                **_cuerpos(fetcher, item),
            }
            for item in items
            if es_seguible(item)
        )
    barra.fin(f"{len(salida)} convocatorias")
    avisos = [f"convocatorias pasadas: no se pudieron leer {fallos} días del BOE"] if fallos else []
    return salida, avisos
