"""Configuración, rutas y constantes del proyecto."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "oposiciones"
USER_AGENT = (
    "oposiciones-cli/0.1 (+https://github.com/Jotis86/oposiciones_cli; "
    "public employment convocatorias; contact in the repository)"
)

TIMEOUT_SECONDS = 45.0
PACING_SECONDS = 0.6

# TTL en segundos.
TTL_INDEX = 12 * 60 * 60
TTL_BOE_SUMARIO = 6 * 60 * 60
# Los documentos del BOE no cambian una vez publicados (las correcciones son documentos nuevos).
TTL_BOE_DOC = 365 * 24 * 60 * 60
# Días de BOE que se incorporan al índice: cubren los plazos que siguen abiertos.
BOE_DIAS = 45
# La primera vez que se usa el CLI solo se lee la última semana (arranque rápido). Para
# completar el histórico se ejecuta `actualizar`, que lee BOE_DIAS.
BOE_DIAS_INICIAL = 7
# Sin fecha de fin conocida, una convocatoria se considera vigente estos días tras publicarse.
DIAS_VIGENCIA_SIN_PLAZO = 90
TTL_PDF = 7 * 24 * 60 * 60

PAG_BASE = "https://administracion.gob.es"
PAG_EXPORT = f"{PAG_BASE}/content/sling/endpoints/pag/front-elastic/empleo-elastic/exportar"
BOE_SUMARIO = "https://www.boe.es/datosabiertos/api/boe/sumario/{fecha}"
BOE_DOC_XML = "https://www.boe.es/diario_boe/xml.php?id={boe_id}"
BOE_DOC_HTML = "https://www.boe.es/diario_boe/txt.php?id={boe_id}"
DOGA_BASE = "https://www.xunta.gal"
CYL_LISTADO = (
    "https://datosabiertos.jcyl.es/web/jcyl/risp/es/sector-publico/convocatoriaspublicas/"
    "1284165772128.csv"
)
BOPV_ACTOS = (
    "https://api.euskadi.eus/bopv/administrative-acts/{anio}/{mes:02}"
    "?currentPage={pagina}&itemsOfPage=100&lang=SPANISH"
)
BOJA_API = "https://datos.juntadeandalucia.es/api/v0/boja"
BOJA_CALENDARIO = BOJA_API + "/get/calendar?year={anio}"
BOJA_TITULOS = (
    BOJA_API + "/get/search_pagination?campos=id&campos=date&campos=titleSec&campos=organisation&campos=summaryNoHtml"
    "&size={por_pagina}&page={pagina}&date_from={dia}&date_to={dia}&order_by=dateUTC&mode=ASC"
)
BOJA_TEXTO = BOJA_API + "/{id}"
DOGA_SECCION = DOGA_BASE + "/dog/Publicados/{fecha:%Y}/{fecha:%Y%m%d}/Secciones{n}_es.html"

MCP_INSTALL = "uv tool install 'oposiciones-cli[mcp]'"
PDF_INSTALL = "uv tool install 'oposiciones-cli[pdf]'"

# Campos que se pueden usar en --por de stats.
STATS_FIELDS = {
    "comunidad": "comunidad",
    "provincia": "provincia",
    "organismo": "organismo",
    "grupo": "grupo_codigo",
    "ambito": "ambito",
    "mes": "substr(fecha_publicacion, 1, 7)",
    "via": "via",
    "tipo-personal": "seleccion",
    "tipo": "tipo",
}

# Equivalencias orientativas entre la titulación del PAG y el grupo clásico.
GROUP_LEVELS = {
    "A1": 1,
    "A2": 2,
    "B": 3,
    "C1": 3,
    "C2": 4,
    "SIN": 5,
}


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else default


def default_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".cache"
    return _env_path("OPOSICIONES_CACHE_DIR", root / "oposiciones-cli")


def default_data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".local" / "share"
    return _env_path("OPOSICIONES_DATA_DIR", root / "oposiciones-cli")
