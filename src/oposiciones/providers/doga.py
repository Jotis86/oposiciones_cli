"""Convocatorias del Diario Oficial de Galicia (DOG), para la web.

La Xunta autoriza a reutilizar el contenido de su portal, DOG incluido, citando la fuente y sin
desnaturalizarlo (https://www.xunta.gal/aviso-legal-do-portal-da-xunta). Solo se lee la sección
«IV. Oposiciones y concursos», en castellano y en HTML: su ``robots.txt`` pide no recorrer los PDF.

Quedan fuera lo que no es una convocatoria de acceso (listas, tribunales, traslados, libre
designación) y las bolsas. Los ayuntamientos y las universidades gallegas siguen saliendo del BOE,
donde también se anuncian: así no se duplican. Lo mismo la Policía Local de Galicia, cuyo plazo
cuenta desde el BOE («se aprueban las bases… y se convoca» no entra en ``es_convocatoria``).
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from .. import config
from ..errors import ApiChangedError, OposicionesError
from ..http import Fetcher
from ..normalize import clean_text, norm, search_text, today
from ..plazos import PLAZO_ESTIMADO, cierre_estimado, cierre_estimado_meses, fechas_del_plazo
from . import correcciones as corr
from .pdf import _parse_number, analyze_text

COMUNIDAD = "GALICIA"
_SECCION = "oposiciones y concursos"
# Un día tiene como mucho estas secciones; la IV es la cuarta o, si falta alguna, una anterior.
_MAX_SECCION = 4
_SIN_SECCION = b"404"

_ELEMENTO = re.compile(
    r'<p class="dog-toc-organismo">(?P<organismo>.*?)</p>|'
    r'<a href="(?P<url>[^"]*/Anuncio(?P<id>[\w-]+)_es\.html)"[^>]*>(?P<titulo>.*?)</a>',
    re.DOTALL,
)
_CONVOCA = re.compile(
    r"(?:por la que|por el que) se convocan? |se da publicidad a la convocatoria de", re.IGNORECASE
)
_PROCESO = re.compile(
    r"procesos? selectivos?|pruebas selectivas|concurso[- ]oposici[oó]n|"
    r"(?:la|una|de) oposici[oó]n\b",
    re.IGNORECASE,
)
_EN_EL_BOE = re.compile(r"universidad|ayuntamiento|diputaci[oó]n|concello", re.IGNORECASE)
_NO = re.compile(
    r"correcci[oó]n de errores|modifica|elecci[oó]n de (?:destino|plaza)|aspirantes|"
    r"libre designaci[oó]n|traslado|provisi[oó]n de(?:l)? puesto|se resuelve|\bbolsas?\b",
    re.IGNORECASE,
)

_GRUPO = re.compile(r"\bsubgrupo (A1|A2|C1|C2)\b|\bgrupo (B)\b")
_PLAZO = re.compile(
    r"plazo (?:de|para)(?: la)? (?:presentaci[oó]n|presentar)[^.]{0,60}?(?:solicitud|instancia)[^.]*?"
    r"\b(?:ser[aá]|es) de (?P<cuanto>[^.]*?)\s*(?P<unidad>d[ií]as h[aá]biles|d[ií]as naturales|mes(?:es)?)\b"
    r"(?P<resto>[^.]{0,250})",
    re.IGNORECASE,
)
# «Las solicitudes de participación se podrán presentar … hasta el 15 de enero de 2027»
_HASTA = re.compile(
    r"solicitudes[^.]{0,60}presentar[^.]{0,160}?\bhasta el (?:d[ií]a )?(\d{1,2}) de ([a-z]+) de (\d{4})[^.]{0,60}",
    re.IGNORECASE,
)
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
          "octubre", "noviembre", "diciembre")
# Anexo I del Servicio Gallego de Salud, con una celda por línea.
_TABLA_SERGAS = re.compile(
    r"^Subgrupo\nAcceso libre\nPromoci[oó]n interna\n(?:Reserva )?discapacidad\nTotal\nTitulaci[oó]n\n"
    r"(?P<filas>.*?)(?=^ANEXO|\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL,
)
_FILA_SERGAS = re.compile(
    r"^(A1|A2|B|C1|C2)\n(\d+)\n(\d+)\n(\d+)\n(\d+)\n(.+)$", re.MULTILINE
)
_TITULACION = re.compile(r"^[\w.]* ?Titulaci[oó]n(?: acad[eé]mica)?: (.+)$", re.MULTILINE)
_PLAZAS_TITULO = re.compile(r"\b([a-záéíóú]+|\d+) (?:plazas?|puestos?)\b", re.IGNORECASE)
_PLAZAS = re.compile(
    r"(?:objeto|cubrir|cobertura)[^.]{0,60}?(?:\((\d+)\)|\b(\d+)) (?:plazas?|puestos?)\b", re.IGNORECASE
)
# Con una sola escala: «El número de plazas convocadas en la escala … será de tres (3), de las que…».
_PLAZAS_ESCALA = re.compile(r"n[uú]mero de plazas convocadas en la [^.:]*? ser[aá] de [^.:(]{3,30}\((\d+)\)", re.IGNORECASE)
_INTELECTUAL = re.compile(r"plazas reservadas [^.]*discapacidad intelectual", re.IGNORECASE)
_DISCAPACIDAD = re.compile(
    r"reservar[aá]n?[^.]{0,20}\((\d+)\) plazas?[^.]{0,60}personas con discapacidad", re.IGNORECASE
)
_NOMBRE = re.compile(
    r"\b(?:en (?:el|la) |para (?:el|la) )?(?P<nombre>(?:cuerpo|escala|agrupaci[oó]n|categor[ií]a) .+?)"
    r"(?:\s+d(?:e l)?a Administraci[oó]n (?:general|especial)? ?de la (?:Xunta|Comunidad)|"
    r"\s+de la Comunidad Aut[oó]noma|,|\.|$)",
    re.IGNORECASE,
)

# Los cuerpos generales de la Xunta, como los busca la gente: el nombre oficial del de C2 es solo
# «cuerpo auxiliar». Solo sirven para encontrarlos; no se muestran.
_OTROS_NOMBRES = (
    (re.compile(r"cuerpo auxiliar de la Administraci[oó]n general", re.IGNORECASE), "Auxiliar administrativo"),
    (re.compile(r"cuerpo de gesti[oó]n de la Administraci[oó]n general", re.IGNORECASE), "Técnico de gestión"),
)


def _limpio(fragmento: str) -> str:
    return clean_text(html.unescape(re.sub(r"<[^>]+>", " ", fragmento)))


def parse_seccion(cuerpo: bytes) -> dict[str, Any]:
    """Nombre de la sección de un día y sus anuncios."""
    if cuerpo == _SIN_SECCION:
        return {"seccion": "", "anuncios": []}
    texto = cuerpo.decode("utf-8", "replace")
    nombre = re.search(r'<p class="dog-toc-nivel-1">(.*?)</p>', texto, re.DOTALL)
    if not nombre:
        raise ApiChangedError("el sumario del DOG no tiene la estructura esperada")
    organismo = ""
    anuncios: list[dict[str, str]] = []
    for m in _ELEMENTO.finditer(texto):
        if m["organismo"] is not None:
            organismo = _limpio(m["organismo"])
        else:
            anuncios.append({
                "referencia": f"DOG-{m['id']}",
                "titulo": _limpio(m["titulo"]),
                "organismo": organismo,
                "url": config.DOGA_BASE + m["url"] if m["url"].startswith("/") else m["url"],
            })
    return {"seccion": _limpio(nombre.group(1)), "anuncios": anuncios}


def anuncios_del_dia(fetcher: Fetcher, dia: date) -> list[dict[str, str]]:
    """Anuncios de «Oposiciones y concursos»; vacío si no hay DOG ese día o no trae la sección."""
    ttl = config.TTL_BOE_SUMARIO if dia == today() else config.TTL_BOE_DOC
    for n in range(_MAX_SECCION, 0, -1):
        url = config.DOGA_SECCION.format(fecha=dia, n=n)
        try:
            leido = fetcher.get(
                url, source="doga_sumario", ttl=ttl, validate=parse_seccion)
        except ApiChangedError as error:
            if error.http_status == 404:
                # Festivos y días con menos secciones: pasados unos días ya no cambia.
                if (today() - dia).days > 3:
                    fetcher.recordar_ausente(url, source="doga_sumario", cuerpo=_SIN_SECCION)
                continue
            raise
        if _SECCION in norm(leido.parsed["seccion"]):
            return list(leido.parsed["anuncios"])
    return []


def es_convocatoria(titulo: str, organismo: str = "") -> bool:
    return bool(
        _CONVOCA.search(titulo) and _PROCESO.search(titulo) and not _NO.search(titulo)
        and not _EN_EL_BOE.search(organismo)
    )


def parse_anuncio(cuerpo: bytes) -> str:
    """Texto del anuncio, un párrafo por línea, sin la cabecera ni el pie de la página."""
    pagina = cuerpo.decode("utf-8", "replace")
    inicio = pagina.find('class="dog-texto-sumario"')
    fin = pagina.find('class="navegacionAnuncio"')
    if inicio < 0 or fin < inicio:
        raise ApiChangedError("el anuncio del DOG no tiene la estructura esperada")
    bloque = pagina[pagina.index(">", inicio) + 1 : pagina.rfind("<", 0, fin)]
    parrafos = (_limpio(p) for p in re.split(r"</(?:p|h\d|li|tr|div)>", bloque))
    return "\n".join(p for p in parrafos if p)


def leer_anuncio(fetcher: Fetcher, url: str) -> str:
    leido = fetcher.get(url, source="doga_doc", ttl=config.TTL_BOE_DOC, validate=parse_anuncio)
    return str(leido.parsed)


def _plazo(texto: str, publicado: date) -> tuple[list[dict[str, Any]], str | None]:
    """Plazo de solicitudes: (plazos, frase del anuncio si no se puede calcular el cierre)."""
    exacta = _HASTA.search(texto)
    if exacta and exacta[2].lower() in _MESES:
        fin = date(int(exacta[3]), _MESES.index(exacta[2].lower()) + 1, int(exacta[1]))
        if fin > publicado:
            return [{
                "plazo_id": "doga-plazo",
                "inicio": (publicado + timedelta(days=1)).isoformat(),
                "fin": fin.isoformat(),
                "mas_informacion": clean_text(exacta.group(0))[:500],
            }], None
    if fechas := fechas_del_plazo(texto, publicado):
        inicio, fin, frase = fechas
        return [{"plazo_id": "doga-plazo", "inicio": inicio.isoformat(), "fin": fin.isoformat(),
                 "mas_informacion": frase[:500]}], None
    m = _PLAZO.search(texto)
    if not m:
        return [], None
    frase = clean_text(m.group(0))
    desde = norm(m["resto"])
    # Solo se calcula si cuenta desde el DOG. Si cuenta desde el BOE u otra fecha, se da la frase.
    del_dog = "diario oficial de galicia" in desde or re.search(r"\bdog\b", desde)
    otro = re.search(r"boletin|\bboe\b|\bbop\b|pagina web|tablon", desde)
    if not del_dog and (otro or "publicacion" not in desde):
        return [], frase[:400]
    cifra = re.search(r"\d+", m["cuanto"])
    cuanto = int(cifra.group()) if cifra else _parse_number(m["cuanto"].strip())
    if not cuanto:
        return [], frase[:400]
    unidad = norm(m["unidad"])
    if unidad.startswith("mes"):
        fin = cierre_estimado_meses(publicado, cuanto)
    else:
        fin = cierre_estimado(publicado, cuanto, "hábiles" if "habil" in unidad else "naturales")
    return [{
        "plazo_id": PLAZO_ESTIMADO,
        "inicio": (publicado + timedelta(days=1)).isoformat(),
        "fin": fin.isoformat(),
        "mas_informacion": "Estimado desde la publicación en el DOG (no descuenta festivos "
                           f"autonómicos ni locales). {frase}"[:500],
    }], None


def _nombre(titulo: str) -> str:
    """«…para el ingreso … en el cuerpo auxiliar de la Administración general…» → lo que se convoca."""
    m = _NOMBRE.search(titulo)
    if m:
        nombre = re.sub(r"^categor[ií]a (?:de )?(?!\d)", "", m["nombre"], flags=re.IGNORECASE)
        if re.match(r"cuerpo .*Administraci[oó]n (?:general|especial)$", nombre):
            nombre += " de la Xunta de Galicia"
        elif re.match(r"cuerpo ", nombre, re.IGNORECASE):
            nombre += " de la Xunta de Galicia"
        # La escala dice qué puesto es: «…, escala de veterinaria».
        escala = re.search(r", (escala .+?)(?:, (?:en plazas|convocad)|\.|$)", titulo)
        if escala and "escala" not in nombre:
            if re.fullmatch(r"agrupaci[oó]n profesional(?: de personal funcionario)?", nombre, re.IGNORECASE):
                nombre += " de la Xunta de Galicia"
            nombre += f", {escala.group(1)}"
        if _INTELECTUAL.search(titulo):
            nombre += " (plazas reservadas a discapacidad intelectual)"
    else:
        m = re.search(r"\b(?:una|un|\w+) (?:plazas?|puestos?) (?:de |reservad\w+ a )(.+?)(?:,| para | dependientes |\.|$)", titulo)
        nombre = m.group(1) if m else re.split(r"se convocan? |convocatoria de(?:l)? ", titulo)[-1]
    # «categoría 103 del grupo III del personal laboral de la Xunta de Galicia, entrevistador/a…»
    if re.match(r"categor[ií]a \d", nombre, re.IGNORECASE):
        nombre = titulo.rstrip(". ").rsplit(", ", 1)[-1]
    nombre = re.sub(r" dependientes de .*$", "", nombre).strip(" .,")
    return (nombre[:1].upper() + nombre[1:])[:300]


def _tabla_sergas(texto: str) -> dict[str, Any] | None:
    """Grupo, plazas por turno y titulación, si el anexo tiene una sola categoría y las cuentas cuadran."""
    tabla = _TABLA_SERGAS.search(texto)
    filas = _FILA_SERGAS.findall(tabla["filas"]) if tabla else []
    if len(filas) != 1:
        return None
    grupo, *cifras, _ = filas[0]
    # Todas las líneas de la celda: la segunda puede ser otro requisito («Permiso de conducir…»).
    celda = tabla["filas"].split("\n".join(filas[0][:5]), 1)[1] if tabla else ""
    titulacion = " ".join(linea.lstrip("– ").strip() for linea in celda.strip().split("\n"))
    libres, internas, discapacidad, total = map(int, cifras)
    if libres + internas + discapacidad != total:
        return None
    return {"grupo": grupo, "titulacion": titulacion[:600], "plazas": {
        "convocadas": total, "libres": libres, "internas": internas,
        "discapacidad_general": discapacidad, "discapacidad_intelectual": 0}}


def _titulacion(texto: str) -> str | None:
    """Lo que dice el apartado «Titulación», sin equivalencias ni trámites. Con dos distintos, nada."""
    leidas = set()
    for frase in _TITULACION.findall(texto):
        frase = re.split(r"\. (?=Asimismo|Las personas|A efectos|En (?:el )?caso)", frase)[0]
        if "anexo" in frase.lower():
            return None
        leidas.add(frase.strip(" .") + ".")
    return leidas.pop()[:600] if len(leidas) == 1 else None


def registro(item: dict[str, str], texto: str, publicado: date) -> dict[str, Any]:
    """Ficha con la forma de las demás. Lo que no se sabe leer queda vacío, no se supone."""
    titulo = item["titulo"]
    clave = norm(titulo)
    libre, interna = "acceso libre" in clave or "turno libre" in clave, "promocion interna" in clave
    m = _PLAZAS.search(texto)
    en_titulo = _PLAZAS_TITULO.search(titulo)
    total = int(m.group(1) or m.group(2)) if m else (
        _parse_number(en_titulo.group(1)) if en_titulo else None
    )
    escalas = _PLAZAS_ESCALA.findall(texto)
    if total is None and len(escalas) == 1 and len(
        re.findall("número de plazas convocadas en la", texto)
    ) == 1:
        total = int(escalas[0])
    turnos: dict[str, int | None] = dict.fromkeys(
        ("libres", "internas", "discapacidad_general", "discapacidad_intelectual")
    )
    reserva = _DISCAPACIDAD.search(texto)
    if total and reserva and libre and not interna and int(reserva.group(1)) < total:
        discapacidad = int(reserva.group(1))
        turnos = {"libres": total - discapacidad, "internas": 0,
                  "discapacidad_general": discapacidad, "discapacidad_intelectual": 0}
    elif total and _INTELECTUAL.search(titulo) and not interna:
        turnos = {"libres": 0, "internas": 0,
                  "discapacidad_general": 0, "discapacidad_intelectual": total}
    plazas: dict[str, int | None] = {"convocadas": total, **turnos}
    sergas = _tabla_sergas(texto)
    if sergas:
        plazas = sergas["plazas"]
    plazos, plazo_texto = _plazo(texto, publicado)
    # El grupo, solo del título: en el texto salen también los de quien promociona o del tribunal.
    grupos = sorted({a or b for a, b in _GRUPO.findall(titulo)}) or (
        [sergas["grupo"]] if sergas else []
    )
    laboral = "personal laboral" in clave or "contrato laboral" in clave
    raw: dict[str, Any] = {"fuente": "DOG", "plazo_texto": plazo_texto, "turnos": {},
                           "servicios": [n for patron, n in _OTROS_NOMBRES if patron.search(titulo)]}
    if grupos:
        raw |= {"grupo_origen": "anuncio", "grupos": grupos}
    elif laboral:
        raw["laboral"] = True
    data: dict[str, Any] = {
        "referencia": item["referencia"],
        "titulo": _nombre(titulo),
        "descripcion": titulo,
        "organismo": item["organismo"],
        "ambito": "AUTONÓMICO",
        "comunidad": COMUNIDAD,
        "provincia": "",
        "grupo": ", ".join(grupos),
        "grupo_codigo": grupos[0] if len(grupos) == 1 else None,
        "nivel_titulacion": None,
        "cuerpo": "",
        "seleccion": "",
        "via": "Acceso libre y promoción interna" if libre and interna
        else "Promoción interna" if interna else "Acceso libre" if libre
        else "Acceso libre y promoción interna" if sergas and plazas["libres"] and plazas["internas"]
        else "",
        "viagrupo": "",
        "tipo": "CONVOCATORIA",
        "plazas": plazas,
        "plazos": plazos,
        "fecha_publicacion": publicado.isoformat(),
        "fecha_disposicion": None,
        "diario": "DOG",
        "boe_id": None,
        "requisitos": "",
        "observaciones": "",
        "titulacion": (sergas["titulacion"] if sergas else _titulacion(texto)) or "",
        "unidad": "",
        "codigogrupo": "",
        "disposiciones": [],
        "enlaces": {"pdf": "", "info": item["url"], "pruebas": "", "web": ""},
        "raw": raw,
        "source": {"name": "DOG - Anuncio", "url": item["url"]},
    }
    data["search_text"] = search_text(data)
    return data


def analizar(texto: str, record: dict[str, Any]) -> dict[str, Any]:
    """Tasa, requisitos y temario del anuncio. Las plazas y la titulación ya van en la ficha, leídas
    de su apartado: ``analyze_text`` se equivoca con estos textos (tomaba la firma por titulación)."""
    payload = analyze_text(texto, record)
    extraido = payload["extraido"]
    extraido["plazas"] = extraido["titulacion"] = None
    extraido["pruebas"] = []
    extraido["requisitos"] = []
    if extraido.get("tasa"):
        # La frase entera empieza por las leyes y salía cortada antes del importe.
        importe = re.search(r"[^.,\n]{0,80}\b(?:importe|tasa)\b[^.,\n]{0,40}\d+,\d{2} (?:euros|€)", texto)
        extraido["tasa"]["evidencia"] = clean_text(importe.group(0)) if importe else None
    temario = extraido.get("temario") or {}
    if not temario.get("temas") or temario["temas"] != len(
        re.findall(r"^Tema ", texto, re.MULTILINE)
    ):
        extraido["temario"] = None
    payload["warnings"] = []
    payload["fuente"] = {"tipo": "doga", "url": record["enlaces"]["info"]}
    return payload


# --- Correcciones -------------------------------------------------------------------------------
# El DOG corrige con otro anuncio, días después, titulado «CORRECCIÓN DE ERRORES. Resolución de 23 de
# julio de 2026 por la que se convoca…» (o «…por la que se modifica la Resolución de…»), que cita el
# diario en el que salió la original. Con esas dos fechas y el título se sabe cuál es sin suponer.

_CORRIGE = re.compile(
    r"^correcci[oó]n de err|modifica|rectifica|sin efecto|suspend|ampl[ií]a\w* (?:el|del|los) plazo|"
    r"(?:nuevo|(?:re)?abre\w*(?: el| un)?) plazo", re.IGNORECASE,
)
_DE_OTRA_COSA = re.compile(
    r"\btribunal|\blistas?\b|listados|relaci[oó]n|baremo|nombra|aspirantes|se resuelve|calificar|destino",
    re.IGNORECASE,
)
_FECHA = r"(\d{1,2}) de ([a-z]+)(?: de (\d{4}))?"
_DISPOSICION = re.compile(rf"\b(?:resoluci[oó]n|orden|anuncio) (?:conjunta )?de(?:l d[ií]a)? {_FECHA}", re.IGNORECASE)
_DOG_CITADO = re.compile(
    rf"(?:Diario Oficial de Galicia|\bDOG)\W{{0,3}}(?:n[uú]m(?:ero|\.)?|n\.?º)\s*\d+[^,;)]{{0,12}},? de {_FECHA}",
    re.IGNORECASE,
)
_DONDE_DICE = re.compile(
    r"donde dice:?\s*«(.+?)»\s*[.,;:]*\s*debe decir:?\s*«(.+?)»(?=\s*[.,;]*\s*(?:\n|$))",
    re.IGNORECASE | re.DOTALL,
)
_NUEVO_PLAZO = re.compile(
    r"(?:nuevo|ampl[ií]a\w*(?: el| del)?|(?:re)?abre\w*(?: el| un)?) plazo (?:de|para)(?: la)? present",
    re.IGNORECASE,
)
# Palabras que cambian entre el título de la original y el de su corrección.
_SIN_PESO = {"de", "del", "la", "el", "las", "los", "en", "y", "por", "para", "a"}
_PERSONA = re.compile(r"\b(?:D\.|D\.?ª|[Dd]on|[Dd]oña) ?[A-ZÁÉÍÓÚÑ]|\*{3}|\bDNI\b")


def es_correccion(titulo: str, organismo: str = "") -> bool:
    """Por el título: corrige o modifica una convocatoria, no una lista, un tribunal ni un destino."""
    return bool(
        _CORRIGE.search(titulo) and re.search(r"convoca", titulo, re.IGNORECASE)
        and _PROCESO.search(titulo) and not _DE_OTRA_COSA.search(titulo)
        and not _EN_EL_BOE.search(organismo)
    )


def _fechas(patron: re.Pattern[str], texto: str) -> set[tuple[int, int, int | None]]:
    """(día, mes, año o ``None``): el DOG omite el año cuando es el mismo."""
    return {
        (int(d), _MESES.index(mes.lower()) + 1, int(anio) if anio else None)
        for d, mes, anio in patron.findall(texto) if mes.lower() in _MESES
    }


def _coincide(citadas: set[tuple[int, int, int | None]], otras: set[tuple[int, int, int | None]]) -> bool:
    return any(
        a[:2] == b[:2] and (a[2] is None or b[2] is None or a[2] == b[2])
        for a in citadas for b in otras
    )


def _palabras(titulo: str) -> set[str]:
    """Lo que se convoca, desde «se convoca», sin las palabras que no distinguen."""
    desde = re.split(r"se convocan? |convocatoria de(?:l)? ", titulo)[-1]
    return set(re.findall(r"[a-z0-9]+", norm(desde))) - _SIN_PESO


def interpretar(item: dict[str, str], texto: str, publicado: date) -> dict[str, Any]:
    """Una corrección, con la forma de ``correcciones.interpretar``."""
    titulo = item["titulo"]
    sustituciones = []
    for dice, debe in _DONDE_DICE.findall(texto):
        par = [clean_text(t).strip(" .") for t in (dice, debe)]
        if all(par) and par[0] != par[1]:
            sustituciones.append(par)
    parrafo = next((p for p in texto.split("\n") if _NUEVO_PLAZO.search(p) and p != titulo), None)
    amplia = bool(parrafo or _NUEVO_PLAZO.search(titulo))
    return {
        "boe_id": item["referencia"],
        "fecha": publicado.isoformat(),
        "url": item["url"],
        "titulo": titulo,
        "disposiciones": _fechas(_DISPOSICION, titulo),
        "diarios": _fechas(_DOG_CITADO, f"{titulo}\n{texto}"),
        "sin_efecto": bool(re.search(r"deja\w* sin efecto", titulo, re.IGNORECASE)) and not amplia,
        "sustituciones": sustituciones,
        "nuevo_plazo": parrafo,
        "amplia": amplia,
        "dudosa": False,
    }


def _corregidas(correccion: dict[str, Any], leidos: list[dict[str, Any]]) -> tuple[list[str], bool]:
    """Referencias a las que se refiere una corrección y si hay duda entre varias."""
    candidatas = []
    for leido in leidos:
        dia: date = leido["dia"]
        if (
            dia.isoformat() <= correccion["fecha"]
            and _coincide(correccion["diarios"], {(dia.day, dia.month, dia.year)})
            and _coincide(correccion["disposiciones"], _fechas(_DISPOSICION, leido["item"]["titulo"][:120]))
        ):
            candidatas.append(leido["item"])
    # El mismo día salen varias iguales salvo en el cuerpo: manda el título.
    suyas = _palabras(correccion["titulo"])
    iguales = [c for c in candidatas if _palabras(c["titulo"]) == suyas]
    elegidas = iguales or [
        c for c in candidatas
        if len(suyas & _palabras(c["titulo"])) >= 0.8 * len(suyas | _palabras(c["titulo"]))
    ]
    return [c["referencia"] for c in elegidas], len(elegidas) > 1 or not iguales


def _corregir(texto: str, correcciones: list[dict[str, Any]]) -> str:
    """Aplica cada «donde dice» si aparece tantas veces como el DOG lo corrige, ni una más ni menos."""
    for correccion in correcciones:
        if correccion["dudosa"]:
            continue
        pares = [tuple(s) for s in correccion["sustituciones"]]
        for dice, debe in dict.fromkeys(pares):
            patron = re.compile(r"(?<![\w-])" + r"\s+".join(map(re.escape, dice.split())) + r"(?![\w-])")
            veces = sum(otro == dice for otro, _ in pares)
            if len(patron.findall(texto)) == veces == pares.count((dice, debe)):
                texto = patron.sub(lambda _, debe=debe: debe, texto)  # type: ignore[misc]
    return texto


def _anotar(ficha: dict[str, Any], correcciones: list[dict[str, Any]]) -> None:
    """Aviso y enlace de cada corrección y, si se puede calcular, el plazo que abre."""
    notas = []
    for c in correcciones:
        nota = f"El DOG publicó una corrección el {'/'.join(reversed(c['fecha'].split('-')))} ({c['boe_id']})"
        if c["dudosa"]:
            nota += ", pero no está claro a qué convocatoria se refiere: compruébalo."
        else:
            # Nunca nombres de personas (un tribunal corregido, por ejemplo).
            cambios = [par for par in corr.cambios(c) if not _PERSONA.search(" ".join(par))]
            if cambios:
                nota += " que cambia " + "; ".join(f"«{antes}» por «{ahora}»" for antes, ahora in cambios)
            if len({tuple(s) for s in c["sustituciones"]}) > len(cambios):
                nota += " y hace más cambios" if cambios else " con varios cambios"
            nota += "."
            plazos = _plazo(c["nuevo_plazo"], date.fromisoformat(c["fecha"]))[0] if c["nuevo_plazo"] else []
            if plazos and all(p["fin"] < plazos[0]["fin"] for p in ficha["plazos"]):
                ficha["plazos"] = plazos
                ficha["raw"]["plazo_reabierto"] = True
                nota += f" Abre un nuevo plazo: «{c['nuevo_plazo'][:300]}»."
            elif c["amplia"]:
                nota += " Cambia el plazo; la fecha nueva hay que mirarla en esa corrección."
        notas.append(nota)
        ficha["disposiciones"].append({
            "id": c["boe_id"], "descripcion": c["titulo"], "fuente": "DOG", "fecha_disposicion": None,
            "fecha_publicacion": c["fecha"], "mas_informacion": c["url"],
        })
    ficha["observaciones"] = " ".join(notas)
    ficha["search_text"] = search_text(ficha)


def ficha_corregida(
    item: dict[str, str], texto: str, publicado: date, correcciones: list[dict[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Ficha y análisis con las correcciones aplicadas; ``None`` si la convocatoria quedó sin efecto."""
    if corr.anulada(correcciones):
        return None
    correcciones = sorted(correcciones, key=lambda c: c["fecha"])
    corregido = _corregir(texto, correcciones)
    ficha = registro({**item, "titulo": _corregir(item["titulo"], correcciones)}, corregido, publicado)
    if correcciones:
        _anotar(ficha, correcciones)
    return ficha, analizar(corregido, ficha)


def sincronizar(
    fetcher: Fetcher, desde: date, hasta: date,
    progreso: Callable[[int, int], None] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[str]]:
    """Fichas, análisis por referencia y avisos. Un fallo del DOG nunca impide publicar el BOE."""
    fichas: list[dict[str, Any]] = []
    analisis: dict[str, dict[str, Any]] = {}
    avisos: list[str] = []
    vistos: set[str] = set()
    leidos: list[dict[str, Any]] = []
    correcciones: list[dict[str, Any]] = []
    fallidos = seguidos = 0
    dias = [hasta - timedelta(days=n) for n in range((hasta - desde).days + 1)]
    dias = [d for d in dias if d.weekday() < 5]
    for n, dia in enumerate(dias, start=1):
        if progreso:
            progreso(n, len(dias))
        try:
            anuncios = anuncios_del_dia(fetcher, dia)
        except OposicionesError:
            fallidos, seguidos = fallidos + 1, seguidos + 1
            if seguidos == 3:
                avisos.append("DOG: tres días seguidos sin poder leerlo; se deja de intentar")
                break
            continue
        seguidos = 0
        for item in anuncios:
            corrige = es_correccion(item["titulo"], item["organismo"])
            if item["referencia"] in vistos or not (
                corrige or es_convocatoria(item["titulo"], item["organismo"])
            ):
                continue
            vistos.add(item["referencia"])
            try:
                texto = leer_anuncio(fetcher, item["url"])
                if corrige:
                    correcciones.append(interpretar(item, texto, dia))
                else:
                    leidos.append({"item": item, "texto": texto, "dia": dia})
            except Exception as error:  # noqa: BLE001 - un anuncio raro no debe tumbar el resto
                avisos.append(f"DOG: no se pudo leer {item['referencia']} ({type(error).__name__})")
    suyas: dict[str, list[dict[str, Any]]] = {}
    for correccion in correcciones:
        referencias, dudosa = _corregidas(correccion, leidos)
        for referencia in referencias:
            suyas.setdefault(referencia, []).append({**correccion, "dudosa": dudosa})
    for leido in leidos:
        referencia = leido["item"]["referencia"]
        try:
            resultado = ficha_corregida(
                leido["item"], leido["texto"], leido["dia"], suyas.get(referencia, [])
            )
        except Exception as error:  # noqa: BLE001 - un anuncio raro no debe tumbar el resto
            avisos.append(f"DOG: no se pudo leer {referencia} ({type(error).__name__})")
            continue
        if resultado:
            fichas.append(resultado[0])
            analisis[referencia] = resultado[1]
    if fallidos:
        avisos.append(f"DOG: no se pudieron leer {fallidos} días")
    return fichas, analisis, avisos
