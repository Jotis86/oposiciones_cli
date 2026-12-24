"""Convocatorias de la Junta de Castilla y León, de su portal de datos abiertos, para la web.

Es un CSV diario con licencia CC BY 4.0 (https://datosabiertos.jcyl.es/web/es/catalogo-datos/terminos.html):
plazas por turno, tasa y plazo con sus dos fechas. No dice la titulación, que está en unos PDF que su
``robots.txt`` pide no recorrer (tampoco el BOCYL deja recorrer sus anuncios). La del personal laboral
sale de su convenio (``cyl_convenio``); si no la da, queda vacía. Siempre se enlaza a la ficha oficial.

Solo entran las de ingreso libre y promoción interna. Quedan fuera las bolsas, las interinidades y las
pruebas para quien ya tiene el puesto.
"""

from __future__ import annotations

import csv
import html
import io
import re
from datetime import date
from typing import Any

from .. import config
from ..errors import ApiChangedError
from ..http import Fetcher
from ..normalize import clean_text, norm, parse_date, search_text
from . import cyl_convenio

COMUNIDAD = "CASTILLA Y LEÓN"
_COLUMNAS = {
    "Título", "Clasificador", "Tipo", "Organismo gestor", "Numero de plazas",
    "Turno libre (acceso general)", "Turno personas con discapacidad",
    "Promoción interna (acceso general)", "Promoción interna (turno discapacidad)", "Tasas",
    "Nombres de documentos", "Fecha BOCYL", "Fecha de inicio", "Fecha de finalización",
    "Identificador", "Enlace al contenido",
}
_LIBRE = re.compile(r"(?:ingreso|turno) libre", re.IGNORECASE)
_INTERNA = re.compile(r"promoci[oó]n interna", re.IGNORECASE)
_TASA = re.compile(r"(\d+(?:,\d{1,2})?)\s*(?:euros?|€)?\s*\(Grupo ([A-E][12]?|I{1,3}|IV|V)\)", re.IGNORECASE)
# La tasa usa aún los grupos antiguos. Equivalencia de la disposición transitoria tercera del
# Estatuto Básico del Empleado Público (BOE-A-2015-11719).
_GRUPOS = {"A": "A1", "B": "A2", "C": "C1", "D": "C2", "A1": "A1", "A2": "A2", "C1": "C1", "C2": "C2"}
_POSTERIOR = re.compile(
    r"\b((?:correcci[oó]n|modificaci[oó]n|ampliaci[oó]n)[^,()]{0,60}) \(BOCyL (\d{1,2})-(\d{1,2})-(\d{4})\)",
    re.IGNORECASE,
)
_URL = re.compile(r"https://(?:\w+\.)*jcyl\.es/\S+$")


def parse_listado(cuerpo: bytes) -> list[dict[str, str]]:
    texto = cuerpo.decode("utf-8-sig", "replace")
    filas = list(csv.reader(io.StringIO(texto, newline=""), delimiter=";"))
    if len(filas) < 2 or not _COLUMNAS <= set(filas[0]):
        raise ApiChangedError("el listado de Castilla y León no tiene las columnas esperadas")
    return [dict(zip(filas[0], f, strict=True)) for f in filas[1:] if len(f) == len(filas[0])]


def es_convocatoria(fila: dict[str, str]) -> bool:
    clases = fila["Clasificador"]
    return fila["Tipo"] == "Convocatoria" and bool(_LIBRE.search(clases) or _INTERNA.search(clases))


def _entero(valor: str) -> int:
    """«4 (Las plazas reservadas para…)» → 4; vacío → 0."""
    m = re.match(r"\s*(\d+)", valor)
    return int(m.group(1)) if m else 0


def _plazas(fila: dict[str, str], libre: bool, interna: bool) -> dict[str, int | None]:
    """Reparto por turnos solo si suma el total; si todas son de promoción interna, no hace falta."""
    total = _entero(fila["Numero de plazas"]) or None
    libres = _entero(fila["Turno libre (acceso general)"])
    discapacidad = _entero(fila["Turno personas con discapacidad"])
    internas = _entero(fila["Promoción interna (acceso general)"]) + _entero(
        fila["Promoción interna (turno discapacidad)"]
    )
    turnos: dict[str, int | None] = dict.fromkeys(
        ("libres", "internas", "discapacidad_general", "discapacidad_intelectual")
    )
    if total and interna and not libre:
        turnos = {**dict.fromkeys(turnos, 0), "internas": total}
    elif total and libres + discapacidad + internas == total:
        turnos = {"libres": libres, "internas": internas,
                  "discapacidad_general": discapacidad, "discapacidad_intelectual": 0}
    return {"convocadas": total, **turnos}


def _titulo(titulo: str) -> str:
    """«Peón (2024/2025)», «Archiveros (Promoción interna) (2023)»: sin el año de la oferta ni el turno."""
    return clean_text(re.sub(r"\s*\((?:promoci[oó]n interna|[\d/ -]+)\)", "", titulo, flags=re.IGNORECASE))


def registro(fila: dict[str, str]) -> dict[str, Any] | None:
    """Ficha con la forma de las demás; ``None`` si faltan el identificador, las fechas o el enlace."""
    numero, url = fila["Identificador"].strip(), fila["Enlace al contenido"].strip()
    publicada = parse_date(fila["Fecha BOCYL"])
    inicio, fin = parse_date(fila["Fecha de inicio"]), parse_date(fila["Fecha de finalización"])
    if not (numero.isdigit() and publicada and inicio and fin and inicio <= fin and _URL.match(url)):
        return None
    clases = fila["Clasificador"]
    libre, interna = bool(_LIBRE.search(clases)), bool(_INTERNA.search(clases))
    laboral = "personal laboral. " in norm(clases) or "Personal Laboral." in clases
    tasa = _TASA.search(fila["Tasas"])
    grupo = _GRUPOS.get(tasa.group(2).upper()) if tasa and not laboral else None
    gestor = clean_text(fila["Organismo gestor"]).split(", ")[0]
    organismo = "Junta de Castilla y León" + (f", {gestor}" if gestor.startswith("Consejería") else "")
    raw: dict[str, Any] = {"fuente": "CYL", "plazo_texto": None, "turnos": {}, "servicios": []}
    if grupo:
        raw |= {"grupo_origen": "tasa", "grupos": [grupo]}
    if laboral:
        raw["laboral"] = True
    titulo = _titulo(fila["Título"])
    pide = cyl_convenio.requisitos(titulo, tasa.group(2)) if laboral and tasa else None
    titulacion, nivel, otros = pide or ("", None, "")
    if pide:
        raw |= {"titulacion_origen": cyl_convenio.ORIGEN, "nivel_exigido": nivel}
    via = " y ".join(t for t, hay in (("acceso libre", libre), ("promoción interna", interna)) if hay)
    data: dict[str, Any] = {
        "referencia": f"CYL-{numero}",
        "titulo": titulo,
        "descripcion": clean_text(fila["Título"]),
        "organismo": organismo,
        "ambito": "AUTONÓMICO",
        "comunidad": COMUNIDAD,
        "provincia": "",
        "grupo": grupo or "",
        "grupo_codigo": grupo,
        "nivel_titulacion": None,
        "cuerpo": "",
        "seleccion": "",
        "via": via[:1].upper() + via[1:],
        "viagrupo": "",
        "tipo": "CONVOCATORIA",
        "plazas": _plazas(fila, libre, interna),
        "plazos": [{"plazo_id": "cyl-plazo", "inicio": inicio.isoformat(), "fin": fin.isoformat(),
                    "mas_informacion": ""}],
        "fecha_publicacion": publicada.isoformat(),
        "fecha_disposicion": None,
        "diario": "BOCYL",
        "boe_id": None,
        "requisitos": otros,
        "observaciones": " ".join(
            f"Castilla y León publicó después una {clean_text(que).lower()} (BOCYL del "
            f"{int(d):02}/{int(m):02}/{a}): está en la ficha oficial."
            for que, d, m, a in _POSTERIOR.findall(html.unescape(fila["Nombres de documentos"]))
        ),
        "titulacion": titulacion,
        "unidad": "",
        "codigogrupo": "",
        "disposiciones": [],
        "enlaces": {"pdf": "", "info": url, "pruebas": "", "web": ""},
        "raw": raw,
        "source": {"name": "Junta de Castilla y León - Datos abiertos", "url": url},
    }
    data["search_text"] = search_text(data)
    return data


def analizar(fila: dict[str, str], record: dict[str, Any]) -> dict[str, Any]:
    """La tasa, con la forma de ``pdf.analyze_text``. Lo demás no lo dice el listado."""
    tasa = _TASA.search(fila["Tasas"])
    extraido: dict[str, Any] = {
        "tasa": {"valor": float(tasa.group(1).replace(",", ".")), "confianza": 1.0,
                 "evidencia": None} if tasa else None,
    }
    return {
        "extraido": extraido, "warnings": [],
        "fuente": {"tipo": "cyl", "url": record["enlaces"]["info"]},
    }


def sincronizar(
    fetcher: Fetcher, desde: date,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[str]]:
    """Fichas que cierran desde ``desde``, análisis por referencia y avisos."""
    leido = fetcher.get(
        config.CYL_LISTADO, source="cyl_empleo", ttl=config.TTL_BOE_SUMARIO, validate=parse_listado
    )
    fichas: list[dict[str, Any]] = []
    analisis: dict[str, dict[str, Any]] = {}
    raras = 0
    for fila in leido.parsed:
        if not es_convocatoria(fila):
            continue
        ficha = registro(fila)
        if ficha is None:
            # De las antiguas no importa; una reciente que no se entiende, sí.
            publicada = parse_date(fila["Fecha BOCYL"])
            raras += bool(not publicada or (desde - publicada).days < config.BOE_DIAS)
        elif ficha["plazos"][0]["fin"] >= desde.isoformat():
            fichas.append(ficha)
            analisis[ficha["referencia"]] = analizar(fila, ficha)
    avisos = [f"Castilla y León: {raras} convocatorias recientes sin fechas o enlace"] if raras else []
    if leido.stale:
        avisos.append("Castilla y León: no responde; se usa la última copia")
    return fichas, analisis, avisos
