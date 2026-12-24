"""Oposiciones de Cataluña, del CIDO (Diputación de Barcelona), para la web.

Es una API abierta con licencia CC BY 4.0 (https://dadesobertes.diba.cat/datasets/cido-processos-selectius):
plazas, titulación, grupo y último día del plazo. Reúne lo que publican la Generalitat, los ayuntamientos y
otros entes públicos catalanes. Los textos están en catalán y se dejan tal cual; para que se encuentren al
buscar en castellano, la ficha lleva aparte ``palabras`` con los puestos más comunes traducidos.

Solo entran oposiciones y concursos-oposición abiertos y con fecha de cierre. Quedan fuera
las bolsas, lo que el CIDO marca como temporal, los concursos de méritos, lo reservado a quien ya es funcionario y lo que sale en el
BOE, que ya se lee allí. De los anuncios enlazados no se copia nada: su resumen puede llevar nombres.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from datetime import date
from typing import Any

from .. import config, geografia
from ..errors import ApiChangedError
from ..http import Fetcher
from ..normalize import clean_text, norm, parse_date, search_text

_CAMPOS = {
    "institucioDesenvolupat", "idAmbit", "titol", "borsaTreball", "dataInici", "dataFinalitzacio",
    "observacionsTermini", "idSistemaSeleccio", "idTipusPersonal", "idGrupTitulacio", "titulacioRequerida",
    "altresRequisits", "numPlaces", "placesReservadesDiscapacitat", "observacions", "accesTramit", "idEstat",
    "urlCido",
}
# Códigos de la documentación de la API (cido_jsonapi_web_diba.pdf).
_ABIERTO = 3
_SISTEMAS = {4: "Concurso-oposición", 6: "Oposición"}
_NO_TEMPORAL, _LABORAL = {2, 5, 10}, 10
_AMBITOS = {4: "AUTONÓMICO", 5: "LOCAL", 6: "LOCAL", 7: "LOCAL", 8: "LOCAL", 71: "LOCAL", 72: "LOCAL",
            93: "AUTONÓMICO"}  # sin los cuerpos del Estado (10), que salen en el BOE
_PROVINCIAS = {5: "BARCELONA", 6: "GIRONA", 7: "LLEIDA", 8: "TARRAGONA"}
_BOLETINES = {"BOPB": "BARCELONA", "BOPG": "GIRONA", "BOPL": "LLEIDA", "BOPT": "TARRAGONA"}
_GRUPOS = {1: "A1", 2: "A2", 3: "C1", 4: "C2", 5: "SIN", 8: "B"}  # 7 es «A1 o A2»: no se elige

_NO_ENTRA = re.compile(
    r"cal ser (?:personal|funcionari|treballador)|comissio de serveis|mobilitat interadministrativa|"
    r"contracte de relleu|promocio interna|fins a trobar|fins a la cobertura|data orientativa"
)

# Nivel de estudios que dice el texto, del más bajo al más alto: con títulos alternativos cuenta el primero.
_NIVELES = [
    (re.compile(r"sense requisits? de titulacio|certificat d.?escolaritat"), "SIN", {5}),
    (re.compile(r"secundari\w* obligatori|\beso\b|graduat escolar"), "C2", {4}),
    (re.compile(r"\bbatxiller"), "C1", {3}),
    (re.compile(r"\b(?:grau superior|tecnic superior)\b"), "B", {3, 8}),
    (re.compile(r"\bdiplomatura\b"), "A2", {2}),
    (re.compile(r"\b(?:grau|llicenciatura|llicenciat|titol universitari)\b"), "A1", {1}),
]
_PIDE_MAS = re.compile(r"\b(?:master|doctor|especialitat|habilit)")

# Raíz catalana → castellano. Solo sirve para buscar; no se enseña.
_PALABRAS = {
    "administratiu": "administrativo", "advocat": "abogado", "agent": "agente", "ajudant": "ayudante",
    "analista": "analista", "aparcament": "aparcamiento", "arquitecte": "arquitecto",
    "arxiver": "archivero", "atencio": "atención", "auxiliar": "auxiliar", "bibliotecari": "bibliotecario",
    "bomber": "bombero", "cap": "jefe", "caporal": "cabo", "comptabilitat": "contabilidad",
    "comptable": "contable", "consergeria": "conserjería", "conserge": "conserje", "cuiner": "cocinero",
    "delineant": "delineante", "dret": "derecho", "economia": "economía", "economista": "economista",
    "educador": "educador", "electricista": "electricista", "encarregat": "encargado", "enginyer": "ingeniero",
    "enginyeria": "ingeniería", "esports": "deportes", "fisioterapeuta": "fisioterapeuta", "fuster": "carpintero",
    "gestio": "gestión", "infermer": "enfermero", "infermeria": "enfermería", "informatic": "informático",
    "informatica": "informática", "inspector": "inspector", "jardiner": "jardinero", "jardineria": "jardinería",
    "jurista": "jurista", "juridic": "jurídico", "laboratori": "laboratorio", "lletrat": "letrado",
    "llicenciatura": "licenciatura", "manteniment": "mantenimiento", "medi": "medio", "medicina": "medicina",
    "mestre": "maestro", "metge": "médico", "mitja": "medio", "monitor": "monitor", "musica": "música",
    "netejador": "limpiador", "neteja": "limpieza", "notificador": "notificador", "obres": "obras",
    "oficial": "oficial", "operari": "operario", "ordenanca": "ordenanza", "paleta": "albañil", "peo": "peón",
    "periodista": "periodista", "pintor": "pintor", "policia": "policía", "professor": "profesor",
    "projectes": "proyectos", "psicoleg": "psicólogo", "psicologia": "psicología",
    "recepcionista": "recepcionista", "recursos": "recursos", "salut": "salud", "secretari": "secretario",
    "serveis": "servicios", "social": "social", "socorrista": "socorrista", "tecnic": "técnico",
    "treball": "trabajo", "treballador": "trabajador", "tresorer": "tesorero", "vetlla": "vela",
    "veterinari": "veterinario", "viaria": "viaria", "vigilant": "vigilante", "zelador": "celador",
    "llar": "guardería", "infants": "infantil", "vials": "viales", "xofer": "chófer",
}


def parse_oposicions(cuerpo: bytes) -> list[dict[str, Any]]:
    """Procesos con sus campos, su ``id`` y los BOE en los que salió la convocatoria."""
    try:
        datos = json.loads(cuerpo)
        filas = datos["data"]
        anuncios = {d["id"]: d["attributes"] for d in datos.get("included") or []}
        if len(filas) < datos["meta"]["totalResourceCount"]:
            raise ApiChangedError("el CIDO no ha devuelto todas las convocatorias")
        salida = []
        for fila in filas:
            if not _CAMPOS <= set(fila["attributes"]):
                raise ApiChangedError("las convocatorias del CIDO no tienen los campos esperados")
            suyos = [anuncios[x["id"]] for x in fila["relationships"]["documents"].get("data") or []
                     if x["id"] in anuncios]
            salida.append({**fila["attributes"], "id": str(fila["id"]), "anuncios": suyos})
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ApiChangedError("la respuesta del CIDO no tiene el formato esperado") from error
    return salida


def es_convocatoria(fila: dict[str, Any]) -> bool:
    notas = norm(f"{fila['titol']} {fila['observacions'] or ''} {fila['observacionsTermini'] or ''}")
    return (
        fila["idEstat"] == _ABIERTO and not fila["borsaTreball"] and fila["idSistemaSeleccio"] in _SISTEMAS
        and fila["idTipusPersonal"] in _NO_TEMPORAL and fila["idAmbit"] in _AMBITOS and not _NO_ENTRA.search(notas)
    )


def _convocatorias(fila: dict[str, Any]) -> list[dict[str, Any]]:
    """Los anuncios que convocan, no los de la oferta pública de empleo."""
    return [a for a in fila["anuncios"] if "convocat" in norm(a.get("fase"))]


def en_boe(fila: dict[str, Any]) -> set[str]:
    """Sus anuncios del BOE, menos la oferta de empleo, que no convoca nada."""
    return {
        ref for a in fila["anuncios"] if norm(a.get("fase")) != "oferta publica"
        for ref in re.findall(r"BOE-A-\d{4}-\d+", f"{a.get('urlPdf') or ''} {a.get('urlHtml') or ''}")
    }


def _organismo(nombre: str) -> str:
    """«Ajuntament d'Olot» → «Ayuntamiento de Olot», como en el BOE. Los demás, con su nombre oficial."""
    nombre = clean_text(nombre)
    nombre = re.sub(r"^Ajuntament del ", "Ayuntamiento de El ", nombre)
    nombre = re.sub(r"^Ajuntament (?:de |d['’])l(?=['’])", "Ayuntamiento de L", nombre)
    nombre = re.sub(r"^Ajuntament de l(?=(?:a|es) )", "Ayuntamiento de L", nombre)
    return re.sub(r"^Ajuntament (?:de |d['’])", "Ayuntamiento de ", nombre)


def _titulo(titol: str) -> str:
    """«2 places d'Educador social» → «Educador social»."""
    return clean_text(re.sub(r"^\d+ pla(?:ça|ces) (?:de |d['’])", "", clean_text(titol)))


def nivel(titulacio: str, grupo_cido: int | None) -> str | None:
    """Nivel de estudios, solo si el texto y el grupo que da el CIDO dicen lo mismo."""
    texto = norm(titulacio)
    if _PIDE_MAS.search(texto):
        return None
    for patron, valor, grupos in _NIVELES:
        if patron.search(texto):
            return valor if grupo_cido in grupos else None
    return None


def palabras(*textos: str) -> str:
    """Las palabras conocidas de esos textos, en castellano y sin repetir."""
    vistas = (_PALABRAS.get(p) or _PALABRAS.get(p.removesuffix("s"))
              for p in re.findall(r"[a-z]+", norm(" ".join(textos)).replace("caps de setmana", "")))
    return " ".join(dict.fromkeys(p for p in vistas if p))


def _provincia(fila: dict[str, Any], titulo: str) -> str | None:
    """La del boletín provincial, que no falla; si no hay uno solo, la del CIDO o la que diga el título."""
    boletines = {_BOLETINES[a["butlleti"]] for a in fila["anuncios"] if a.get("butlleti") in _BOLETINES}
    if len(boletines) == 1:
        return boletines.pop()
    entre = re.search(r"\(([^()]+)\)$", titulo)  # «… (Barcelona)»
    provincia = _PROVINCIAS.get(fila["idAmbit"]) or (geografia.provincia(entre.group(1)) if entre else None)
    return provincia if geografia.comunidad_de(provincia) == geografia.CAT else None


def _url(valor: Any) -> str:
    texto = str(valor or "").strip()
    return texto if texto.startswith(("https://", "http://")) else ""


def registro(fila: dict[str, Any]) -> dict[str, Any] | None:
    """Ficha con la forma de las demás; ``None`` si faltan el cierre, la publicación o el enlace."""
    fin, inicio = parse_date(fila["dataFinalitzacio"]), parse_date(fila["dataInici"])
    fechas = [f for f in (parse_date(a.get("dataPublicacio")) for a in _convocatorias(fila)) if f]
    url = _url(fila["urlCido"])
    if not (fila["id"].isdigit() and fin and fechas and url) or (inicio and inicio > fin):
        return None
    titulo, organismo = _titulo(fila["titol"]), _organismo(fila["institucioDesenvolupat"])
    titulacion = clean_text(fila["titulacioRequerida"])
    if norm(titulacion).startswith("vegeu"):  # «Vegeu les bases»: no la dice
        titulacion = ""
    laboral = fila["idTipusPersonal"] == _LABORAL
    grupo = None if laboral else _GRUPOS.get(fila["idGrupTitulacio"])
    raw: dict[str, Any] = {"fuente": "CIDO", "plazo_texto": None, "turnos": {}, "servicios": [],
                           "palabras": palabras(titulo, titulacion)}
    if grupo:
        raw |= {"grupo_origen": "anuncio", "grupos": [grupo]}
    if laboral:
        raw |= {"laboral": True, "nivel_exigido": nivel(titulacion, fila["idGrupTitulacio"])}
    data: dict[str, Any] = {
        "referencia": f"CIDO-{fila['id']}",
        "titulo": titulo,
        "descripcion": clean_text(fila["titol"]),
        "organismo": organismo,
        "ambito": _AMBITOS[fila["idAmbit"]],
        "comunidad": geografia.CAT,
        "provincia": _provincia(fila, titulo) or "",
        "grupo": grupo or "",
        "grupo_codigo": grupo,
        "nivel_titulacion": None,
        "cuerpo": "",
        "seleccion": _SISTEMAS[fila["idSistemaSeleccio"]],
        "via": "Acceso libre",  # el CIDO solo recoge las de acceso libre
        "viagrupo": "",
        "tipo": "CONVOCATORIA",
        "plazas": {"convocadas": fila["numPlaces"] or None, "libres": None, "internas": None,
                   "discapacidad_general": fila["placesReservadesDiscapacitat"] or None,
                   "discapacidad_intelectual": None},
        "plazos": [{"plazo_id": "cido-plazo",
                    "inicio": inicio.isoformat() if inicio else None, "fin": fin.isoformat(),
                    "mas_informacion": ""}],
        "fecha_publicacion": max(fechas).isoformat(),
        "fecha_disposicion": None,
        "diario": "CIDO",
        "boe_id": None,
        "requisitos": clean_text(fila["altresRequisits"]),
        "observaciones": "",
        "titulacion": titulacion,
        "unidad": "",
        "codigogrupo": "",
        "disposiciones": [],
        "enlaces": {"pdf": "", "info": url, "pruebas": "", "web": _url(fila["accesTramit"])},
        "raw": raw,
        "source": {"name": "CIDO - Diputació de Barcelona", "url": url},
    }
    data["search_text"] = f"{search_text(data)} {norm(raw['palabras'])}"
    return data


def sincronizar(
    fetcher: Fetcher, desde: date, publicadas: Collection[dict[str, Any]] = (),
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[str]]:
    """Fichas que cierran desde ``desde`` y no salen en el BOE, análisis por referencia y avisos.

    Con ``publicadas`` (las fichas del BOE) se quita también la que el CIDO aún no ha enlazado con su
    anuncio del BOE: mismo organismo y mismo último día.
    """
    leido = fetcher.get(
        config.CIDO_OPOSICIONS, source="cido_oposicions", ttl=config.TTL_BOE_SUMARIO, validate=parse_oposicions
    )
    ya = {(norm(r.get("organismo")), p.get("fin")) for r in publicadas for p in r.get("plazos") or []}
    fichas: list[dict[str, Any]] = []
    sin_fecha = 0
    for fila in leido.parsed:
        if not es_convocatoria(fila) or en_boe(fila):
            continue
        ficha = registro(fila)
        if ficha is None:
            sin_fecha += 1
        elif (fin := ficha["plazos"][0]["fin"]) >= desde.isoformat() and (norm(ficha["organismo"]), fin) not in ya:
            fichas.append(ficha)
    avisos = [f"CIDO: {sin_fecha} convocatorias sin fecha de cierre no se publican"] if sin_fecha else []
    if leido.stale:
        avisos.append("CIDO: no responde; se usa la última copia")
    analisis = {f["referencia"]: {"extraido": {}, "warnings": [],
                                  "fuente": {"tipo": "cido", "url": f["enlaces"]["info"]}} for f in fichas}
    return fichas, analisis, avisos
