"""Fuente principal: buscador de convocatorias de empleo público del PAG.

El PAG (Punto de Acceso General) expone un buscador oficial que agrega convocatorias
estatales, autonómicas y locales. La exportación se obtiene con una petición POST al
endpoint interno ``empleo-elastic/exportar``; devuelve un XML con un máximo de 10.000
registros. Es un endpoint no documentado: cualquier cambio de formato se trata como
``ApiChangedError`` y el BOE queda como fuente de respaldo.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any

from .. import config
from ..errors import ApiChangedError
from ..http import Fetched, Fetcher
from ..normalize import (
    clean_text,
    days_between,
    group_code,
    iso_date,
    norm,
    parse_date,
    parse_plazas,
    plazo_estado,
    search_text,
    today,
)
from ..plazos import PLAZO_ESTIMADO

EXPORT_DATA = {
    "type": "xml",
    "exportSize": "10000",
    "pag_tam": "10000",
    "tam": "10000",
    "p": "0",
    "pag_desde": "0",
    "numRegistrosMostrar": "10000",
    "p.limit": "10000",
    "pag_sort": "desc",
}

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_BOE_ID = re.compile(r"BOE-[A-Z]-\d{4}-\d+")


def fetch(fetcher: Fetcher) -> Fetched:
    return fetcher.post(
        config.PAG_EXPORT,
        source="pag",
        ttl=config.TTL_INDEX,
        data=EXPORT_DATA,
        timeout=120.0,
        # Se interpreta antes de guardar: un XML roto o una página de error con HTTP 200
        # no sustituye a la última copia válida de la caché.
        validate=parse,
    )


def _text(element: ET.Element | None, path: str) -> str:
    if element is None:
        return ""
    return clean_text(element.findtext(path))


def _children(record: ET.Element, tag: str) -> list[ET.Element]:
    return list(record.findall(tag))


def _boe_id(url: str) -> str | None:
    match = _BOE_ID.search(url or "")
    return match.group(0) if match else None


def _disposiciones(record: ET.Element) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in _children(record, "disposiciones"):
        items.append(
            {
                "id": _text(item, "id"),
                "descripcion": _text(item, "descripcion"),
                "fuente": _text(item, "fuente"),
                "fecha_disposicion": _text(item, "fechadisposicion"),
                "fecha_publicacion": _text(item, "fechapublicacion"),
                "mas_informacion": _text(item, "masinformacion"),
                "documento": _text(item, "documento"),
            }
        )
    return items


def _plazos(record: ET.Element, base: date) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in _children(record, "plazos"):
        inicio = parse_date(item.findtext("fechainicio"))
        fin = parse_date(item.findtext("fechafin"))
        items.append(
            {
                "plazo_id": _text(item, "id"),
                "inicio": inicio.isoformat() if inicio else None,
                "fin": fin.isoformat() if fin else None,
                "estado": plazo_estado(inicio, fin, base),
                "dias_restantes": days_between(fin, base) if fin else None,
                "mas_informacion": _text(item, "masinformacion"),
            }
        )
    return items


def _global_state(plazos: list[dict[str, Any]]) -> str:
    states = {plazo["estado"] for plazo in plazos}
    for candidate in ("abierto", "proximo", "cerrado"):
        if candidate in states:
            return candidate
    return "desconocido"


def _closing(plazos: list[dict[str, Any]], base: date) -> tuple[str | None, int | None]:
    future: list[dict[str, Any]] = []
    for plazo in plazos:
        fin = parse_date(plazo.get("fin"))
        if fin is not None and fin >= base:
            future.append(plazo)
    if future:
        selected = min(future, key=lambda item: item["fin"])
        return selected["fin"], selected.get("dias_restantes")
    closed = [plazo for plazo in plazos if plazo.get("fin")]
    if closed:
        selected = max(closed, key=lambda item: item["fin"])
        return selected["fin"], selected.get("dias_restantes")
    return None, None


def to_record(record: ET.Element, base: date | None = None) -> dict[str, Any]:
    ref = base or today()
    disposiciones = _disposiciones(record)
    plazos = _plazos(record, ref)
    first = disposiciones[0] if disposiciones else {}
    mas_info = first.get("mas_informacion", "")

    data = {
        "referencia": _text(record, "referencia") or _text(record, "id"),
        "titulo": _text(record, "descripcion") or _text(record, "cuerpo") or _text(record, "titulo"),
        "descripcion": _text(record, "descripcion"),
        "organismo": _text(record, "organo") or _text(record, "administracionconvocante"),
        "ambito": _text(record, "ambito"),
        "comunidad": _text(record, "comunidadautonoma"),
        "provincia": _text(record, "provincia"),
        "grupo": _text(record, "grupo") or _text(record, "titulacion"),
        "grupo_codigo": group_code(
            _text(record, "idniveltitulacion"),
            _text(record, "grupo") or _text(record, "titulacion"),
            _text(record, "codigogrupo"),
        ),
        "nivel_titulacion": _text(record, "idniveltitulacion") or None,
        "cuerpo": _text(record, "cuerpo"),
        "seleccion": _text(record, "seleccion"),
        "via": _text(record, "via"),
        "viagrupo": _text(record, "viagrupo"),
        "tipo": _text(record, "tipoconvocatoria") or "CONVOCATORIA",
        "plazas": parse_plazas(
            _text(record, "plazas"),
            _text(record, "plazasconvocadas"),
            _text(record, "plazaslibres"),
            _text(record, "plazasinternas"),
            _text(record, "plazasdiscapacidadgeneral"),
            _text(record, "plazasdiscapacidadintelectual"),
        ),
        "plazos": plazos,
        "fecha_publicacion": iso_date(_text(record, "fechapublicacion"))
        or iso_date(first.get("fecha_disposicion")),
        "fecha_disposicion": iso_date(first.get("fecha_disposicion")),
        "diario": _text(record, "diariopublicacion") or first.get("fuente", ""),
        "boe_id": _boe_id(mas_info),
        "requisitos": _text(record, "requisitos"),
        "observaciones": _text(record, "observaciones"),
        "titulacion": _text(record, "titulacion"),
        "unidad": _text(record, "unidad"),
        "codigogrupo": _text(record, "codigogrupo"),
        "disposiciones": disposiciones,
        "enlaces": {
            "pdf": mas_info,
            "info": first.get("documento", "") or mas_info,
            "pruebas": _text(record, "pruebasselectivas"),
            "web": _text(record, "direccioninternet"),
        },
        "raw": {
            "id": _text(record, "id"),
            "referencia": _text(record, "referencia"),
            "administracion_convocante": _text(record, "administracionconvocante"),
            "comunidad_id": _text(record, "comunidadid"),
            "provincia_id": _text(record, "provinciaId"),
            "tipo_plazas": _text(record, "tipoplazas"),
            "plazas_texto": _text(record, "plazas"),
            "publicacion": _text(record, "fechapublicacion"),
        },
        "source": {
            "name": "PAG - Buscador de convocatorias de empleo público",
            "url": config.PAG_EXPORT,
            "cached": False,
            "stale": False,
        },
    }

    cierre, dias = _closing(plazos, ref)
    data["cierre"] = cierre
    data["dias_restantes"] = dias
    data["estado"] = _global_state(plazos)
    data["search_text"] = search_text(data)
    return data


def parse(body: bytes, base: date | None = None) -> list[dict[str, Any]]:
    text = _CONTROL.sub("", body.decode("utf-8", "replace"))
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ApiChangedError(
            "el XML del PAG no se pudo interpretar; puede haber cambiado el formato",
            extra={"detail": str(exc)},
        ) from exc

    records = root.findall("convocatorias")
    if not records:
        raise ApiChangedError(
            "el XML del PAG no contiene convocatorias; puede haber cambiado el formato"
        )
    return [to_record(record, base) for record in records]


def compact(record: dict[str, Any]) -> dict[str, Any]:
    """Versión reducida para listados y MCP."""
    keys = (
        "referencia",
        "titulo",
        "organismo",
        "ambito",
        "comunidad",
        "provincia",
        "grupo_codigo",
        "cuerpo",
        "seleccion",
        "via",
        "tipo",
        "fecha_publicacion",
        "cierre",
        "dias_restantes",
        "estado",
    )
    data = {key: record.get(key) for key in keys}
    plazas = record.get("plazas") or {}
    data["plazas"] = plazas.get("convocadas")
    data["plazas_libres"] = plazas.get("libres")
    data["plazas_internas"] = plazas.get("internas")
    general = plazas.get("discapacidad_general")
    intelectual = plazas.get("discapacidad_intelectual")
    data["plazas_discapacidad"] = (
        None if general is None and intelectual is None else (general or 0) + (intelectual or 0)
    )
    data["enlaces"] = record.get("enlaces")
    # Las convocatorias que el PAG aún no tiene vienen del BOE, con el cierre estimado.
    data["fuente"] = "BOE" if str(record.get("referencia") or "").startswith("BOE-") else "PAG"
    raw = record.get("raw") or {}
    data["grupo_origen"] = raw.get("grupo_origen") or (
        (data["fuente"] if record.get("grupo_codigo") else None)
    )
    if raw.get("grupos") and (len(raw["grupos"]) > 1 or raw.get("grupo_incompleto")):
        data["grupos"] = raw["grupos"]
    if raw.get("grupo_incompleto"):
        data["grupo_incompleto"] = True
    if raw.get("laboral"):
        data["laboral"] = True
    if raw.get("servicios"):
        data["servicios"] = raw["servicios"]
    if raw.get("reapertura") or raw.get("plazo_reabierto"):
        data["plazo_reabierto"] = True
    data["cierre_estimado"] = any(
        p.get("plazo_id") == PLAZO_ESTIMADO and p.get("fin") == record.get("cierre")
        for p in record.get("plazos") or []
    )
    return data


def raw_json(record: dict[str, Any]) -> str:
    return json.dumps(record.get("raw") or {}, ensure_ascii=False, separators=(",", ":"))


def normalize_query(value: str | None) -> str:
    return norm(value or "")
