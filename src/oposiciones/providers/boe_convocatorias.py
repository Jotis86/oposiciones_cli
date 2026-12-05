"""Convocatorias nuevas desde el sumario diario del BOE.

El PAG no recoge todo: en el otoño de 2026 tenía alrededor del 16 % de las convocatorias de
ayuntamientos y diputaciones que se anunciaron en el BOE, y tardaba de 1 a 3 días en incorporar
las estatales. Por ley, las convocatorias locales se anuncian en el BOE (el plazo cuenta desde
ese anuncio), así que el sumario de la sección 2B es la fuente más completa y más rápida.

Cada anuncio se convierte en una ficha con la forma de las del PAG:

- ``referencia`` es el identificador del BOE (``BOE-A-…``), ``fuente`` es ``BOE``.
- Organismo y provincia salen del título ("…del Ayuntamiento de Utebo (Zaragoza), referente a
  la convocatoria para proveer…"); las plazas, el plazo, el grupo y la titulación, del texto.
- El cierre se **estima** contando hábiles o naturales desde el día siguiente a la
  publicación (``plazos.cierre_estimado``) y se marca como estimado.

Si el PAG ya tiene la convocatoria (mismo identificador del BOE), se usa la del PAG.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from .. import geografia
from ..errors import ApiChangedError, BlockedError, OfflineError, OposicionesError
from ..http import Fetcher
from ..normalize import clean_text, norm, search_text
from ..plazos import PLAZO_ESTIMADO, cierre_estimado, cierre_estimado_meses
from . import boe
from .pdf import analyze_text

_NUEVA = re.compile(
    r"referente a la convocatoria para proveer|"
    r"por la que se convoca\w* (?:el |los |un |una )?(?:proceso|procesos|pruebas|"
    r"concurso-oposici|oposici)|"
    r"se convoca\w* (?:proceso|procesos|pruebas) selectiv|"
    r"se publica la convocatoria de(?:l)? (?:proceso|procedimiento)s? selectiv",
    re.IGNORECASE,
)
# Lo que no es una convocatoria nueva de acceso: correcciones, listas de un proceso en
# marcha, provisión de puestos entre funcionarios (libre designación, traslados).
_NO_NUEVA = re.compile(
    r"correcci|corrigen|modifica|rectifica|deja sin efecto|anula|"
    r"relaci[oó]n (?:provisional |definitiva )?de|admitidas y excluidas|puestos? de trabajo|"
    r"libre designaci|traslados|provisi[oó]n de puestos|concurso de m[eé]ritos|"
    r"concurso espec[ií]fico|comisi[oó]n de servicios|vocales",
    re.IGNORECASE,
)
# Exclusiones decididas: los concursos de acceso a cuerpos docentes universitarios exigen
# acreditación previa y el PAG tampoco los recoge.
_EXCLUIDA = re.compile(
    r"concurso de acceso a (?:la |las )?plazas? (?:vinculadas? )?de (?:los )?cuerpos docentes",
    re.IGNORECASE,
)
# Palabras de convocatoria. Un anuncio descartado que las tiene sin que lo explique ninguna
# regla de descarte puede ser una convocatoria con una fórmula nueva: se señala para revisarlo.
_PARECE_CONVOCATORIA = re.compile(r"convoca|selectiv|oposici|para proveer", re.IGNORECASE)
_ORGANISMOS = (
    r"Ayuntamiento|Diputaci[oó]n|Consell|Consejo|Cabildo|Mancomunidad|Mancomunitat|Consorcio|"
    r"Comarca|Junta Vecinal|Entidad Local|Universidad|Universitat|Universidade|Unibertsitatea|"
    r"Patronato|Organismo Aut[oó]nomo|Agencia|Instituto|Servicio|Área Metropolitana|"
    r"Àrea Metropolitana|Gerencia|Agrupaci[oó]n"
)
# El nombre acaba antes de "referente a…"/"por la que…" o de un organismo dependiente
# (", Patronato Municipal…"). Otras comas son parte del nombre: "Ayuntamiento de Castell
# d'Aro, Platja d'Aro i s'Agaró".
_ORGANISMO = re.compile(
    rf",\s+(?:(?:de la|del|de los|de las|de|da|do|das|dos)\s+)?"
    rf"((?:Presidencia de la\s+)?(?:{_ORGANISMOS}).*?)"
    rf"(?=,\s+(?:{_ORGANISMOS})\b|,?\s+referente|,?\s+por la que)",
    re.IGNORECASE,
)
# Organismo -> provincia cuando el título no la trae entre paréntesis.
_ORGANISMO_PROVINCIA = re.compile(
    rf"\b(?:{_ORGANISMOS})\b.*?\b(?:de la|de los|de las|del|de|da|do|das|dos)\s+(.+)$",
    re.IGNORECASE,
)
_CATEGORIA = re.compile(
    r"^\s*((?:una|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|\d{1,4}|"
    r"[a-záéíóúñ]+(?: y [a-záéíóúñ]+)?))\s+plazas?\s+(?:de|del)\s+(.+?)(?:,|\s+de la plantilla|"
    r"\s+perteneciente|\s+mediante|\s+por el sistema|\.\s|$)",
    re.IGNORECASE,
)
_CUERPO = re.compile(
    r"\b(?:en el|en la|a la|al|en los|en las)\s+((?:Cuerpo|Escala|Subescala|categor[ií]a|"
    r"Carrera)\s+[^,.;]+?)(?:,|\.|;|\s+del Ministerio|\s+de la Administraci[oó]n|$)",
    re.IGNORECASE,
)


# Escala, subescala y clase de la plaza: "perteneciente a la escala de Administración
# General, subescala Auxiliar" o "…de Administración Especial, subescala Técnica, clase
# Media". Solo con "perteneciente(s) a la": así no se confunde con la escala de origen que se
# exige en la promoción interna.
_SUBESCALA = re.compile(
    r"pertenecientes?\s+a\s+la\s+escala:?\s+(?:de\s+)?Administraci[oó]n\s+"
    r"(General|Especial)[,;]?\s+subescala:?\s+([A-Za-zÁÉÍÓÚáéíóúñÑ ]+?)"
    r"(?:(?:[,;]|,?\s+y)\s+clase:?\s+([A-Za-zÁÉÍÓÚáéíóúñÑ ]+?))?"
    r"(?=\s*[,;.(]|\s+por\s|\s+y\s|\s+mediante|\s+del?\s|\s+en\s|$)",
    re.IGNORECASE,
)
# Grupo de cada subescala de la Administración local (TRRL, RDLeg. 781/1986, arts. 169-172,
# y EBEP, disp. trans. 3.ª). La subescala Subalterna son agrupaciones profesionales (SIN).
# Servicios Especiales (Policía Local, cometidos especiales, oficios) no tiene un grupo fijo,
# y la clase Auxiliar de la subescala Técnica puede ser B o C1: no se deducen.
_GRUPO_GENERAL = {
    "tecnica": "A1",
    "gestion": "A2",
    "administrativa": "C1",
    "auxiliar": "C2",
    "subalterna": "SIN",
}
_GRUPO_ESPECIAL_TECNICA = {"superior": "A1", "media": "A2"}
# En Administración General la clase no existe en la ley, pero muchos anuncios la añaden. Si
# no cuadra con la subescala ("subescala Administrativa y clase Auxiliar" para una plaza de
# Auxiliar Administrativo, que es C2), el anuncio se contradice y no se deduce nada.
_CLASE_COHERENTE = {
    "tecnica": {"superior", "tecnica"},
    "gestion": {"media", "gestion"},
    "administrativa": {"administrativa"},
    "auxiliar": {"auxiliar"},
    "subalterna": {"subalterna"},
}


def _grupo_de_subescala(escala: str, subescala: str, clase: str | None) -> str | None:
    escala, subescala, clase = norm(escala), norm(subescala), norm(clase)
    if escala == "general":
        if clase and clase not in _CLASE_COHERENTE.get(subescala, set()):
            return None
        return _GRUPO_GENERAL.get(subescala)
    if escala == "especial" and subescala == "tecnica":
        return _GRUPO_ESPECIAL_TECNICA.get(clase)
    return None


def grupo_por_subescala(texto: str) -> dict[str, Any] | None:
    """Grupo deducido de la escala y subescala de cada plaza que cita el anuncio.

    Se mira plaza por plaza (un párrafo "Dos plazas de…" cada una). Una plaza sin subescala
    (personal laboral) o con una sin grupo fijo por ley (Servicios Especiales, clase que
    contradice la subescala) tiene grupo desconocido: no se adivina.

    Devuelve ``None`` si no se conoce el grupo de ninguna plaza. Si no, ``grupos`` son los
    conocidos e ``incompleto`` dice si alguna plaza quedó sin grupo; ``grupo`` solo se da
    cuando todas las plazas son de un único grupo conocido.
    """
    plazas = [p for p in texto.split("\n\n") if _CATEGORIA.match(p)] or [texto]
    grupos: list[str] = []
    evidencias: list[str] = []
    incompleto = False
    for plaza in plazas:
        coincidencias = list(_SUBESCALA.finditer(plaza))
        if not coincidencias:
            incompleto = True
        for match in coincidencias:
            grupo = _grupo_de_subescala(match.group(1), match.group(2), match.group(3))
            if grupo is None:
                incompleto = True
                continue
            if grupo not in grupos:
                grupos.append(grupo)
            evidencias.append(clean_text(match.group(0)))
    if not grupos:
        return None
    return {
        "grupo": grupos[0] if len(grupos) == 1 and not incompleto else None,
        "grupos": grupos,
        "incompleto": incompleto,
        "evidencia": "; ".join(dict.fromkeys(evidencias))[:300],
    }


def es_convocatoria_nueva(item: dict[str, Any]) -> bool:
    titulo = item.get("titulo") or ""
    return bool(_NUEVA.search(titulo)) and not _NO_NUEVA.search(titulo)


def descarte_dudoso(item: dict[str, Any]) -> bool:
    """Descartado sin una razón explícita, pero con palabras de convocatoria: quizá una
    fórmula que ``_NUEVA`` aún no reconoce (así se perdieron dos de la Universidad de
    Zaragoza). No se incorpora; se avisa para revisarlo."""
    titulo = item.get("titulo") or ""
    return (
        not es_convocatoria_nueva(item)
        and not _NO_NUEVA.search(titulo)
        and not _EXCLUIDA.search(titulo)
        and bool(_PARECE_CONVOCATORIA.search(titulo))
    )


# Porcentaje de fichas sin un dato a partir del cual el formato del BOE puede haber cambiado.
# En la auditoría de diciembre de 2026 era 0 en todos (116 fichas).
UMBRAL_CALIDAD = 0.10
MINIMO_FICHAS = 20


def calidad(
    registros: list[dict[str, Any]], dudosos: list[dict[str, Any]]
) -> dict[str, Any]:
    """Cuántas fichas del BOE se quedaron sin cada dato y qué descartes conviene revisar.

    Un aumento brusco indica que el BOE ha cambiado de redacción y las reglas ya no la
    reconocen (los datos quedan vacíos, no se inventan)."""
    locales = [r for r in registros if r.get("ambito") == "LOCAL"]
    faltan = {
        "sin_plazas": sum(1 for r in registros if (r.get("plazas") or {}).get("convocadas") is None),
        "sin_plazo": sum(1 for r in registros if not r.get("plazos")),
        # Solo locales: en las estatales el organismo es el ministerio (sale del departamento).
        "locales_sin_organismo": sum(
            1 for r in locales
            if norm(r.get("organismo")) == norm((r.get("raw") or {}).get("departamento"))
        ),
        "locales_sin_provincia": sum(1 for r in locales if not r.get("provincia")),
    }
    return {
        "fichas": len(registros),
        **faltan,
        "descartes_dudosos": [
            {"boe_id": d.get("boe_id"), "titulo": (d.get("titulo") or "")[:200]}
            for d in dudosos
        ],
    }


def alertas(datos: dict[str, Any]) -> list[str]:
    """Avisos legibles a partir de ``calidad``."""
    textos = []
    total = datos.get("fichas") or 0
    if total >= MINIMO_FICHAS:
        nombres = {
            "sin_plazas": "sin plazas", "sin_plazo": "sin plazo",
            "locales_sin_organismo": "locales sin organismo",
            "locales_sin_provincia": "locales sin provincia",
        }
        for clave, nombre in nombres.items():
            if datos.get(clave, 0) / total > UMBRAL_CALIDAD:
                textos.append(
                    f"{datos[clave]} de {total} fichas del BOE {nombre}: puede que el BOE haya "
                    "cambiado de formato; revisa con `oposiciones estado`"
                )
    dudosos = datos.get("descartes_dudosos") or []
    if dudosos:
        ids = ", ".join(d["boe_id"] for d in dudosos[:3]) + ("…" if len(dudosos) > 3 else "")
        textos.append(
            f"{len(dudosos)} anuncios del BOE parecen convocatorias pero no se han incorporado "
            f"({ids}); `oposiciones estado` los lista"
        )
    return textos


# Universidades que dependen del Estado y no de una comunidad autónoma.
_UNIVERSIDADES_ESTATALES = (
    "universidad nacional de educacion a distancia",
    "universidad internacional menendez pelayo",
)


def _ambito(departamento: str, titulo: str = "") -> str:
    clave = norm(departamento)
    if "administracion local" in clave:
        return "LOCAL"
    if clave.startswith("ministerio") or "administracion general del estado" in clave:
        return "NACIONAL"
    if any(nombre in norm(titulo) for nombre in _UNIVERSIDADES_ESTATALES):
        return "NACIONAL"
    return "AUTONÓMICO"


def _organismo(titulo: str, departamento: str) -> str:
    match = _ORGANISMO.search(titulo)
    if match:
        return clean_text(re.sub(r"\s*\([^)]*\)\s*$", "", match.group(1)))
    return _capitalizar(departamento) if departamento.isupper() else departamento


_MINUSCULAS = {"de", "del", "la", "las", "los", "y", "e", "el", "para", "a", "en"}


def _capitalizar(texto: str) -> str:
    """"MINISTERIO DE DEFENSA" -> "Ministerio de Defensa"."""
    palabras = texto.lower().split()
    return " ".join(
        p if (i and p in _MINUSCULAS) else p[:1].upper() + p[1:] for i, p in enumerate(palabras)
    )


def _provincia(titulo: str) -> str | None:
    """Provincia entre paréntesis antes de ", referente a…": "del Ayuntamiento de Utebo
    (Zaragoza)", también si sigue un organismo ("de Vic (Barcelona), Organismo Autónomo…")."""
    antes = re.split(r",\s+referente|,\s+por la que", titulo, maxsplit=1)[0]
    for contenido in reversed(re.findall(r"\(([^()]+)\)", antes)):
        provincia = geografia.provincia(contenido)
        if provincia:
            return provincia
    return None


def _provincia_de_organismo(organismo: str) -> str | None:
    """Provincia deducida del nombre del organismo: "Ayuntamiento de Palencia" -> PALENCIA,
    "Consorcio ... da Coruña" -> A CORUÑA. No se inventa: si el nombre no es una provincia,
    devuelve ``None``."""
    match = _ORGANISMO_PROVINCIA.search(organismo)
    return geografia.provincia(match.group(1)) if match else None


def _numero(palabra: str) -> int | None:
    from .pdf import _parse_number

    return _parse_number(palabra)


def _categorias(texto: str) -> list[tuple[int, str]]:
    """Plazas por categoría en los anuncios: "Dos plazas de Administrativo/a, …"."""
    encontradas: list[tuple[int, str]] = []
    for parrafo in texto.split("\n\n"):
        match = _CATEGORIA.match(parrafo)
        if not match:
            continue
        cuantas = _numero(match.group(1))
        nombre = clean_text(match.group(2)).rstrip(".")
        if cuantas is not None and nombre:
            encontradas.append((cuantas, nombre))
    return encontradas


def _titulo(item: dict[str, Any], categorias: list[tuple[int, str]]) -> str:
    if categorias:
        nombres: list[str] = []
        for _, nombre in categorias:
            if nombre not in nombres:
                nombres.append(nombre)
        return "; ".join(nombres)[:300]
    titulo = item.get("titulo") or ""
    match = _CUERPO.search(titulo)
    if match:
        return clean_text(match.group(1))[:300]
    resto = re.split(r"por la que se convoca\w*\s+", titulo, maxsplit=1, flags=re.IGNORECASE)
    return clean_text(resto[-1]).rstrip(".")[:300]


def registro(item: dict[str, Any], documento: dict[str, Any], publicado: date) -> dict[str, Any]:
    """Ficha con la forma de las del PAG a partir de un anuncio del BOE y su texto."""
    texto = documento.get("texto") or ""
    extraido = analyze_text(texto)["extraido"]
    titulo_boe = item.get("titulo") or documento.get("titulo") or ""
    departamento = item.get("departamento") or documento.get("organismo") or ""
    ambito = _ambito(departamento, titulo_boe)
    categorias = _categorias(texto)
    organismo = _organismo(titulo_boe, departamento)

    provincia = None
    if ambito == "LOCAL":
        provincia = _provincia(titulo_boe) or _provincia_de_organismo(organismo)
    comunidad = (
        geografia.comunidad_de(provincia) if provincia
        else geografia.comunidad_de_departamento(departamento)
    )
    if not comunidad and ambito == "AUTONÓMICO":
        # Universidades: "Universidad de Granada" -> Andalucía. Sin provincia en el nombre
        # ("Universidad Rey Juan Carlos"), se queda vacía.
        sede = _provincia_de_organismo(organismo)
        comunidad = geografia.comunidad_de(sede) if sede else None

    plazas = sum(n for n, _ in categorias) if categorias else (
        (extraido.get("plazas") or {}).get("valor")
    )
    plazos: list[dict[str, Any]] = []
    plazo = extraido.get("plazo") or {}
    plazo_raw: dict[str, Any] | None = None
    fin: date | None = None
    if plazo.get("dias") and plazo.get("tipo") in ("hábiles", "naturales"):
        fin = cierre_estimado(publicado, int(plazo["dias"]), plazo["tipo"])
        cuanto = f"{plazo['dias']} días {plazo['tipo']} desde el día siguiente"
        plazo_raw = {"dias": int(plazo["dias"]), "tipo": plazo["tipo"]}
    elif plazo.get("meses"):
        fin = cierre_estimado_meses(publicado, int(plazo["meses"]))
        meses = int(plazo["meses"])
        cuanto = f"{meses} {'mes' if meses == 1 else 'meses'}, de fecha a fecha, desde"
        plazo_raw = {"meses": meses}
    if fin is not None:
        plazos.append({
            "plazo_id": PLAZO_ESTIMADO,
            "inicio": (publicado + timedelta(days=1)).isoformat(),
            "fin": fin.isoformat(),
            "mas_informacion": f"Estimado: {cuanto} a la publicación en el BOE (no descuenta "
                               f"festivos autonómicos ni locales). "
                               f"{plazo.get('evidencia', '')}"[:500],
        })

    grupo = (extraido.get("grupo") or {}).get("valor")
    grupo_texto = ""
    raw_grupo: dict[str, Any] = {}
    if grupo:
        raw_grupo["grupo_origen"] = "anuncio"
    else:
        deducido = grupo_por_subescala(texto)
        if deducido:
            grupo = deducido["grupo"]
            raw_grupo = {
                "grupo_origen": "subescala",
                "grupos": deducido["grupos"],
                "grupo_evidencia": deducido["evidencia"],
            }
            resto = ""
            if deducido["incompleto"]:
                raw_grupo["grupo_incompleto"] = True
                resto = "; otras plazas sin grupo conocido"
            grupo_texto = (
                f"Deducido de la subescala ({', '.join(deducido['grupos'])}{resto}): "
                f"{deducido['evidencia']}"
            )[:300]
    titulacion = (extraido.get("titulacion") or {}).get("valor")
    boe_id = item["boe_id"]
    data: dict[str, Any] = {
        "referencia": boe_id,
        "titulo": _titulo(item, categorias),
        "descripcion": titulo_boe,
        "organismo": organismo,
        "ambito": ambito,
        "comunidad": comunidad or "",
        "provincia": provincia or "",
        "grupo": grupo_texto or grupo or "",
        "grupo_codigo": grupo,
        "nivel_titulacion": None,
        "cuerpo": "",
        "seleccion": "",
        "via": "",
        "viagrupo": "",
        "tipo": "CONVOCATORIA",
        "plazas": {"convocadas": plazas, "libres": None, "internas": None,
                   "discapacidad_general": None, "discapacidad_intelectual": None},
        "plazos": plazos,
        "fecha_publicacion": publicado.isoformat(),
        "fecha_disposicion": documento.get("fecha_disposicion"),
        "diario": "BOE",
        "boe_id": boe_id,
        "requisitos": "",
        "observaciones": "",
        "titulacion": titulacion or "",
        "unidad": "",
        "codigogrupo": "",
        "disposiciones": [],
        "enlaces": {
            "pdf": item.get("url_pdf") or documento.get("url_pdf") or "",
            "info": item.get("url_html") or documento.get("url_html") or "",
            "pruebas": "",
            "web": "",
        },
        "raw": {"fuente": "BOE", "epigrafe": item.get("epigrafe"), "departamento": departamento,
                "plazo": plazo_raw, **raw_grupo},
    }
    data["search_text"] = search_text(data)
    return data


def _corta_el_recorrido(error: OposicionesError) -> bool:
    """Un formato roto o un bloqueo no se arreglan probando otro día; un 5xx sí."""
    return isinstance(error, (ApiChangedError, BlockedError, OfflineError))


def sincronizar(
    fetcher: Fetcher,
    desde: date,
    hasta: date,
    conocidos: set[str],
    progreso: Callable[[int, int], None] | None = None,
    dudosos: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Convocatorias nuevas del BOE entre dos fechas que no están en ``conocidos`` (ids del
    BOE que ya tiene el PAG). Un día que falla no impide leer los demás; si el formato
    cambió o la fuente bloquea, se corta y se devuelve lo obtenido con un aviso.

    Si se pasa ``dudosos``, se añaden ahí los anuncios descartados que parecen convocatorias
    (``descarte_dudoso``)."""
    pendientes: list[tuple[dict[str, Any], date]] = []
    avisos: list[str] = []
    vistos = set(conocidos)
    dia = desde
    while dia <= hasta:
        if dia.weekday() != 6:
            try:
                fetched = boe.fetch_sumario(fetcher, dia)
                sumario = None
                if fetched is not None:
                    sumario = fetched.parsed or boe.parse_sumario(fetched.body)
                items = boe.items(sumario) if sumario is not None else []
            except OposicionesError as error:
                avisos.append(f"no se pudo leer el BOE del {dia.isoformat()} ({error.message})")
                if _corta_el_recorrido(error):
                    break
                items = []
            for item in items:
                boe_id = item.get("boe_id")
                if boe_id and boe_id not in vistos and es_convocatoria_nueva(item):
                    pendientes.append((item, dia))
                    vistos.add(boe_id)
                elif dudosos is not None and descarte_dudoso(item):
                    dudosos.append(item)
        dia += timedelta(days=1)

    registros: list[dict[str, Any]] = []
    for n, (item, publicado) in enumerate(pendientes, start=1):
        if progreso:
            progreso(n, len(pendientes))
        try:
            documento = boe.fetch_document(fetcher, item["boe_id"])
        except OposicionesError as error:
            avisos.append(f"no se pudo leer {item['boe_id']} ({error.message})")
            continue
        try:
            registros.append(registro(item, documento, publicado))
        except Exception as error:  # noqa: BLE001 - un anuncio raro no debe tumbar el resto
            avisos.append(f"no se pudo interpretar {item['boe_id']} ({type(error).__name__})")
    return registros, avisos
