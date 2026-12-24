"""Catálogo de fuentes públicas de empleo público."""

from __future__ import annotations

from dataclasses import dataclass

from . import config


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    url: str
    ttl: int
    kind: str = "xml"
    description: str = ""


SOURCES: dict[str, Source] = {
    "pag": Source(
        "pag",
        "PAG - Buscador de convocatorias de empleo público",
        config.PAG_EXPORT,
        config.TTL_INDEX,
        "xml",
        "Convocatorias estatales, autonómicas y locales publicadas en los boletines",
    ),
    "boe_sumario": Source(
        "boe_sumario",
        "BOE - Sumario del día",
        config.BOE_SUMARIO.format(fecha="YYYYMMDD"),
        config.TTL_BOE_SUMARIO,
        "json",
        "Sección II.B: oposiciones y concursos; alimenta el índice con las convocatorias nuevas",
    ),
    "boe_doc": Source(
        "boe_doc",
        "BOE - Documento",
        config.BOE_DOC_XML.format(boe_id="BOE-A-..."),
        config.TTL_BOE_DOC,
        "xml",
        "Texto completo y metadatos de una disposición",
    ),
    "doga": Source(
        "doga",
        "DOG - Diario Oficial de Galicia",
        "https://www.xunta.gal/diario-oficial-galicia",
        config.TTL_BOE_SUMARIO,
        "html",
        "Oposiciones de la Xunta y del Servicio Gallego de Salud; solo con `exportar --con-doga`",
    ),
    "cyl": Source(
        "cyl",
        "Castilla y León - Convocatorias de empleo público (datos abiertos)",
        config.CYL_LISTADO,
        config.TTL_BOE_SUMARIO,
        "csv",
        "Oposiciones de la Junta de Castilla y León; solo con `exportar --con-cyl`",
    ),
    "bopv": Source(
        "bopv",
        "BOPV - Boletín Oficial del País Vasco (Open Data Euskadi)",
        "https://opendata.euskadi.eus/api-bopv/?api=bopv",
        config.TTL_BOE_SUMARIO,
        "json",
        "Oposiciones del Gobierno Vasco y de Osakidetza; solo con `exportar --con-bopv`",
    ),
    "boja": Source(
        "boja",
        "BOJA - Boletín Oficial de la Junta de Andalucía (datos abiertos)",
        "https://datos.juntadeandalucia.es/api/v0/boja/get/calendar?year=2026",
        config.TTL_BOE_SUMARIO,
        "json",
        "Oposiciones de la Junta de Andalucía y sus agencias; solo con `exportar --con-boja`",
    ),
    "pdf": Source(
        "pdf",
        "PDF de la convocatoria",
        "https://...",
        config.TTL_PDF,
        "pdf",
        "Bases y requisitos publicados por la administración convocante",
    ),
}


def source(key: str) -> Source:
    return SOURCES[key]


def describe() -> list[dict[str, object]]:
    return [
        {
            "key": item.key,
            "name": item.name,
            "url": item.url,
            "format": item.kind,
            "ttl_seconds": item.ttl,
            "description": item.description,
        }
        for item in SOURCES.values()
    ]
