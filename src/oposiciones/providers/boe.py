"""Fuente oficial de respaldo: API de datos abiertos del BOE.

- Sumario diario: ``/datosabiertos/api/boe/sumario/YYYYMMDD`` (JSON).
- Documento: ``/diario_boe/xml.php?id=BOE-A-...`` (XML con el texto completo).

La sección que interesa es ``2B`` (II. Autoridades y personal. - B. Oposiciones y concursos);
``seguir`` usa también la ``2A`` (Nombramientos, situaciones e incidencias).

Los domingos no hay BOE: la API responde 404 y ``fetch_sumario`` devuelve ``None``.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any

from .. import config
from ..cache import Cache
from ..errors import ApiChangedError, NotFoundError, OposicionesError, UpstreamError
from ..http import Fetched, Fetcher
from ..normalize import clean_text, iso_date
from ..normalize import today as today_madrid

_BOE_ID = re.compile(r"BOE-[A-Z]-\d{4}-\d+")


def extract_boe_id(value: str | None) -> str | None:
    if not value:
        return None
    match = _BOE_ID.search(value)
    return match.group(0) if match else None


def _fecha_key(value: date | str) -> str:
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    raw = value.strip()
    if re.fullmatch(r"\d{8}", raw):
        return raw
    parsed = date.fromisoformat(raw[:10])
    return parsed.strftime("%Y%m%d")


def fetch_sumario(fetcher: Fetcher, fecha: date | str) -> Fetched | None:
    """Sumario de un día, o ``None`` si ese día no hay BOE (domingos)."""
    key = _fecha_key(fecha)
    # El sumario de hoy puede completarse durante el día; los pasados no cambian.
    ttl = config.TTL_BOE_SUMARIO if key == today_madrid().strftime("%Y%m%d") else 180 * 24 * 3600
    try:
        return fetcher.get(
            config.BOE_SUMARIO.format(fecha=key),
            source="boe_sumario",
            ttl=ttl,
            # Un sumario inválido no sustituye a la última copia válida de la caché.
            validate=parse_sumario,
        )
    except ApiChangedError as error:
        if error.http_status == 404:
            return None
        raise


def sumario_guardado(cache: Cache, fecha: date | str) -> bool:
    """Si la última actualización leyó el sumario de ese día. No usa la red: `web.yml` lo mira
    para saber si lo que publica lleva el BOE de hoy."""
    try:
        with Fetcher(cache, offline=True) as fetcher:
            return fetch_sumario(fetcher, fecha) is not None
    except OposicionesError:
        return False


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def items(sumario: dict[str, Any], secciones: tuple[str, ...] = ("2B",)) -> list[dict[str, Any]]:
    """Extrae los anuncios de las secciones indicadas del sumario (por defecto, la 2B)."""
    try:
        diarios = _as_list(sumario["data"]["sumario"].get("diario"))
    except (KeyError, TypeError) as exc:
        raise ApiChangedError(
            "el sumario del BOE no tiene la estructura esperada"
        ) from exc

    result: list[dict[str, Any]] = []
    for diario in diarios:
        for seccion in _as_list(diario.get("seccion")):
            if str(seccion.get("codigo")) not in secciones:
                continue
            for departamento in _as_list(seccion.get("departamento")):
                for epigrafe in _as_list(departamento.get("epigrafe")):
                    for item in _as_list(epigrafe.get("item")):
                        if not isinstance(item, dict):
                            continue
                        result.append(
                            {
                                "boe_id": item.get("identificador"),
                                "seccion": str(seccion.get("codigo")),
                                "titulo": clean_text(item.get("titulo")),
                                "departamento": clean_text(departamento.get("nombre")),
                                "epigrafe": clean_text(epigrafe.get("nombre")),
                                "fecha_publicacion": iso_date(
                                    (diario.get("metadatos") or {}).get("fecha_publicacion")
                                    if isinstance(diario.get("metadatos"), dict)
                                    else None
                                ),
                                "url_xml": item.get("url_xml"),
                                "url_html": item.get("url_html"),
                                "url_pdf": (item.get("url_pdf") or {}).get("texto")
                                if isinstance(item.get("url_pdf"), dict)
                                else None,
                            }
                        )
    return result


def parse_sumario(body: bytes) -> dict[str, Any]:
    try:
        payload = json.loads(body.decode("utf-8", "replace"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApiChangedError("el sumario del BOE no es JSON válido") from exc
    status = payload.get("status") or {}
    if str(status.get("code")) not in {"200", "None"}:
        raise UpstreamError(
            f"el BOE devolvió estado {status.get('code')}: {status.get('text')}"
        )
    return payload


def _celdas(fila: ET.Element) -> list[str]:
    return [clean_text("".join(celda.itertext())) for celda in fila if celda.tag in ("th", "td")]


def _tablas(texto: ET.Element | None) -> list[dict[str, Any]]:
    """Tablas del cuerpo del anuncio: título (``caption``), los dos párrafos anteriores
    (a veces el título va fuera de la tabla), cabecera y filas, todo como texto."""
    if texto is None:
        return []
    tablas: list[dict[str, Any]] = []
    anteriores: list[str] = []
    for nodo in texto:
        if nodo.tag == "p":
            contenido = clean_text("".join(nodo.itertext()))
            if contenido:
                anteriores = [*anteriores[-1:], contenido]
            continue
        if nodo.tag != "table":
            continue
        caption = nodo.find("caption")
        filas = [_celdas(tr) for tr in nodo.iter("tr")]
        cabecera = _celdas(next(iter(nodo.iter("thead")), ET.Element("x")).find("tr") or ET.Element("x"))
        tablas.append({
            "titulo": clean_text("".join(caption.itertext())) if caption is not None else "",
            "contexto": " ".join(anteriores),
            "cabecera": cabecera or (filas[0] if filas else []),
            "filas": [f for f in filas if f and f != cabecera],
        })
        anteriores = []
    return tablas


def parse_document(body: bytes) -> dict[str, Any]:
    try:
        root = ET.fromstring(body.decode("utf-8", "replace"))
    except ET.ParseError as exc:
        raise ApiChangedError("el XML del BOE no se pudo interpretar") from exc

    metadata = root.find("metadatos")
    if metadata is None:
        raise ApiChangedError("el XML del BOE no contiene metadatos")

    def text(path: str) -> str:
        return clean_text(metadata.findtext(path))

    paragraphs = [
        clean_text(paragraph.text)
        for paragraph in root.findall("./texto/p")
        if clean_text(paragraph.text)
    ]
    notas = [
        clean_text(note.text)
        for note in root.findall("./analisis/notas/nota")
        if clean_text(note.text)
    ]
    # Anuncios a los que se refiere este, según el análisis documental del BOE.
    anteriores = [
        {
            "boe_id": anterior.get("referencia"),
            "relacion": clean_text(anterior.findtext("palabra")),
            "texto": clean_text(anterior.findtext("texto")),
        }
        for anterior in root.findall("./analisis/referencias/anteriores/anterior")
    ]
    boe_id = text("identificador")
    if not boe_id:
        raise ApiChangedError("el XML del BOE no contiene identificador")
    tablas = _tablas(root.find("texto"))

    return {
        "boe_id": boe_id,
        "titulo": text("titulo"),
        "organismo": text("departamento"),
        "fecha_disposicion": iso_date(text("fecha_disposicion")),
        "fecha_publicacion": iso_date(text("fecha_publicacion")),
        "seccion": text("seccion"),
        "subseccion": text("subseccion"),
        "url_pdf": text("url_pdf"),
        "url_html": config.BOE_DOC_HTML.format(boe_id=boe_id),
        "url_xml": config.BOE_DOC_XML.format(boe_id=boe_id),
        "notas": notas,
        "texto": "\n\n".join(paragraphs),
        "tablas": tablas,
        "anteriores": anteriores,
        "source": {
            "name": "BOE - Documento",
            "url": config.BOE_DOC_XML.format(boe_id=boe_id),
            "cached": False,
            "stale": False,
        },
    }


def fetch_document(fetcher: Fetcher, boe_id: str, ttl: int | None = None) -> dict[str, Any]:
    """Documento del BOE. El texto no cambia, pero el BOE añade su análisis (``anteriores``) unos
    días después: quien lo necesite puede pedir una copia más reciente con ``ttl``."""
    found = extract_boe_id(boe_id)
    if not found:
        raise NotFoundError(f"'{boe_id}' no parece un identificador del BOE")
    fetched = fetcher.get(
        config.BOE_DOC_XML.format(boe_id=found),
        source="boe_doc",
        ttl=config.TTL_BOE_DOC if ttl is None else ttl,
        validate=parse_document,
    )
    document = fetched.parsed if fetched.parsed is not None else parse_document(fetched.body)
    document["source"] = fetched.ref("BOE - Documento")
    return document


def title_from_item(item: dict[str, Any]) -> str:
    return clean_text(item.get("titulo"))
