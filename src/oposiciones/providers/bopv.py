"""Convocatorias del Boletín Oficial del País Vasco (BOPV), para la web.

Open Data Euskadi las publica en una API sin clave, con licencia CC BY 4.0
(https://datos.gob.es/es/catalogo/a16003011-publicaciones-del-boletin-oficial-del-pais-vasco-desde-el-ano-2008).
Trae las del Gobierno Vasco y sus organismos, no las de ayuntamientos ni la universidad, que salen del BOE.

Una orden puede convocar muchas escalas, cada una en su anexo, con sus plazas y su titulación: sale una
ficha por anexo. Las tablas no vienen en la API («Véase el .PDF»): lo que solo está en ellas queda vacío.
Quedan fuera listas, tribunales, puestos de jefatura, traslados y bolsas, y las de maestros y
profesores, que también se anuncian en el BOE.
"""

from __future__ import annotations

import html
import json
import re
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .. import config
from ..errors import ApiChangedError, OposicionesError
from ..http import Fetcher
from ..normalize import clean_text, norm, search_text
from ..plazos import PLAZO_ESTIMADO, cierre_estimado, cierre_estimado_meses, fechas_del_plazo
from .pdf import _parse_number

COMUNIDAD = "PAÍS VASCO"
_SECCION = "oposiciones y concursos"
_MADRID = ZoneInfo("Europe/Madrid")
_MAX_PAGINAS = 10
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
          "octubre", "noviembre", "diciembre")

_CONVOCA = re.compile(r"se convocan? |se aprueban las bases(?: espec[ií]ficas)? que han de regir", re.IGNORECASE)
_PROCESO = re.compile(
    r"(?:procesos?|procedimientos?) selectivos?|pruebas selectivas|concurso[- ]oposici[oó]n", re.IGNORECASE
)
_NO = re.compile(
    r"correcci[oó]n de errores|modifica|tribunal|composici[oó]n|relaci[oó]n(?:es)? |\blistas?\b|resultado|"
    r"se resuelve|desiert|adjudica|nombra|libre designaci[oó]n|traslado|puestos? (?:de trabajo )?de "
    r"(?:jef|direct|supervis|adjunt|responsable|coordina)|cuerpos? de (?:maestr|profesor)",
    re.IGNORECASE,
)
# «Bolsa» también sale en plazas fijas que además crean una bolsa.
_FIJO = re.compile(r"indefinid|fij[oa]|funcionari", re.IGNORECASE)
_CAMBIA = re.compile(r"correcci[oó]n de errores|modifica|sin efecto", re.IGNORECASE)
_NUEVO_PLAZO = re.compile(r"nuevo plazo (?:de|para)(?: la)? present", re.IGNORECASE)

_ANEXO = re.compile(r"ANEXO(?: [IVXLC]+)?\b")
_ANEXO_BASES = re.compile(r"ANEXO [IVXLC]+ BASES ESPEC[IÍ]FICAS DE LA CONVOCATORIA DEL PROCESO SELECTIVO DE ")
_PLAZAS = re.compile(r"^Se convocan? (?P<n>[\d.]+|[a-záéíóú]+) (?:plazas?|puestos?)\b(?: de (?:la (?=escala|agrupaci)|el )?(?P<que>.+))?", re.IGNORECASE)
_TOTAL = re.compile(
    r"(?:total de|cobertura de|provisi[oó]n[^.]{0,80}?, de) ([\d.]+) (?:plazas|puestos)", re.IGNORECASE
)
# Osakidetza: «a) Convocatoria de turno libre: 3 destinos.», «Acceso general: 3.», «Cupo de reserva…: 0.»
_DESTINOS = re.compile(r"^(?:\w\) )?Convocatoria de (turno libre|(?:turno de )?promoci[oó]n interna): ([\d.]+) destinos?", re.IGNORECASE)
_GENERAL = re.compile(r"^Acceso general: ([\d.]+)\.?$", re.IGNORECASE)
_RESERVA = re.compile(r"^Cupo de reserva para personas con discapacidad([^:]*): ([\d.]+)\.?$", re.IGNORECASE)

_FECHA = r"(\d{1,2}) de ([a-z]+)(?: de (\d{4}))?"
_DESDE_HASTA = re.compile(
    rf"desde el (?:d[ií]a )?{_FECHA},? hasta (?:las [\d:.]+(?: horas)? del|el) (?:d[ií]a )?{_FECHA}|"
    rf"iniciar[aá] el (?:d[ií]a )?{_FECHA} y finalizar[aá] el (?:d[ií]a )?{_FECHA}", re.IGNORECASE,
)
_CUENTA = re.compile(
    r"\b(?P<cuanto>\d+|[a-záéíóú]+) (?P<unidad>d[ií]as h[aá]biles|d[ií]as naturales|mes(?:es)?)\b"
    r"(?P<resto>.{0,160})", re.IGNORECASE,
)
_OTRO_TRAMITE = re.compile(
    r"recurso|reclamaci|alegaci|subsana|lista provisional|relaci[oó]n provisional|plazo m[aá]ximo|\bresolver\b", re.IGNORECASE
)
_TASA = re.compile(r"\b(?:tasa|derechos|importe|abonar)\b.{0,200}?\b(\d+,\d{2}|\d+) euros", re.IGNORECASE)
_TASA_GRUPO = re.compile(r"^Grupo (?:A1|A2|B|C1|C2|E)\b[^:]{0,40}: (\d+(?:,\d{2})?) euros", re.IGNORECASE)
_TITULACION = re.compile(
    r"titulaci(?:[oó]n|ones) (?:(?:requerida|exigida)s? )?para (?:el acceso|acceder) .+? (?:es|son) (?P<que>.+)|"
    r"^(?:\w\) )?Estar en posesi[oó]n del (?P<titulo>t[ií]tulo de .+)", re.IGNORECASE,
)
_PERFIL = re.compile(r"(sin|con)? ?exigencia de perfil ling[uü][ií]stico(?: (\d))?", re.IGNORECASE)

# Ley 7/2021, de 11 de noviembre, de los cuerpos y de las escalas de la Administración de la Comunidad
# Autónoma de Euskadi, arts. 9 y 10 (BOE-A-2021-20732, leída el 24/12/2026).
_GRUPOS = (
    ("cuerpo superior de administracion", "A1"),
    ("cuerpo superior facultativo", "A1"),
    ("cuerpo de gestion administrativa", "A2"),
    ("cuerpo tecnico", "A2"),
    ("cuerpo de ayudantes tecnicos", "B"),
    ("cuerpo auxiliar de administracion", "C2"),
    ("cuerpo administrativo", "C1"),
)
_OTROS_NOMBRES = (("cuerpo auxiliar de administracion", "Auxiliar administrativo"),
                  ("cuerpo de gestion administrativa", "Técnico de gestión"))


# --- Lectura de la API --------------------------------------------------------------------------


def _parrafos(contenido: str) -> list[str]:
    trozos = re.split(r"</(?:p|h\d|li|tr|div)>", contenido)
    limpios = (clean_text(html.unescape(re.sub(r"<[^>]+>", " ", t))) for t in trozos)
    return [p for p in limpios if p]


def _dia(marca: Any) -> date | None:
    """La API da las fechas en UTC: «2026-12-21T23:00:00Z» es el 22 de diciembre."""
    try:
        return datetime.fromisoformat(str(marca).replace("Z", "+00:00")).astimezone(_MADRID).date()
    except ValueError:
        return None


def parse_pagina(cuerpo: bytes) -> dict[str, Any]:
    """Anuncios de «Oposiciones y concursos» de una página y cuántas páginas hay."""
    try:
        datos = json.loads(cuerpo)
        items, paginas = datos["items"], int(datos["totalPages"])
        actos = []
        for item in items:
            if _SECCION not in norm(item["section"]):
                continue
            publicado = _dia(item["publishDate"])
            numero = str(item["numOrder"])
            if not publicado or not numero.isdigit():
                raise ValueError("anuncio sin fecha o número")
            url = str(item["mainEntityOfPage"])
            if not url.startswith("https://www.legegunea.euskadi.eus/"):
                raise ValueError("anuncio sin su página oficial")
            actos.append({
                "referencia": f"BOPV-{publicado.year}{int(numero):05}",
                "titulo": clean_text(item["name"]),
                "departamento": clean_text(item.get("department")),
                "publicado": publicado,
                "dispuesto": _dia(item.get("disposalDate")),
                "url": url,
                "parrafos": _parrafos((item.get("text") or {}).get("content") or ""),
            })
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ApiChangedError(f"la API del BOPV no tiene la forma esperada ({error})") from error
    return {"paginas": paginas, "actos": actos}


def actos_del_mes(fetcher: Fetcher, anio: int, mes: int) -> list[dict[str, Any]]:
    actos: list[dict[str, Any]] = []
    pagina = 1
    while pagina <= _MAX_PAGINAS:
        leido = fetcher.get(
            config.BOPV_ACTOS.format(anio=anio, mes=mes, pagina=pagina),
            # También los meses pasados: su copia puede ser de cuando aún no habían acabado.
            source="bopv", ttl=config.TTL_BOE_SUMARIO, timeout=60, validate=parse_pagina,
        ).parsed
        actos += leido["actos"]
        if pagina >= leido["paginas"]:
            break
        pagina += 1
    return actos


# --- Qué entra ----------------------------------------------------------------------------------


def es_convocatoria(titulo: str) -> bool:
    return bool(
        _CONVOCA.search(titulo) and _PROCESO.search(titulo) and not _NO.search(titulo)
        and (not re.search(r"\bbolsas?\b", titulo, re.IGNORECASE) or _FIJO.search(titulo))
    )


def es_cambio(titulo: str) -> bool:
    """Corrige, modifica o deja sin efecto una convocatoria (no una lista ni unas bases generales)."""
    resto = _CAMBIA.sub("", titulo)
    return bool(
        _CAMBIA.search(titulo) and _CONVOCA.search(titulo) and _PROCESO.search(titulo) and not _NO.search(resto)
    )


# --- Datos de una ficha ---------------------------------------------------------------------------


def _fecha(dia: str, mes: str, anio: str | None, otro: str | None = None) -> date | None:
    if mes.lower() not in _MESES or not (anio or otro):
        return None
    try:
        return date(int(anio or otro or 0), _MESES.index(mes.lower()) + 1, int(dia))
    except ValueError:
        return None


def plazo(parrafos: list[str], publicado: date) -> tuple[list[dict[str, Any]], str | None]:
    """Plazo de solicitudes: (plazos, frase del anuncio si no se puede calcular el cierre)."""
    for p in parrafos:
        m = _DESDE_HASTA.search(p)
        if not m or "solicitud" not in p.lower():
            continue
        g = [x for x in m.groups()]
        g = g[:6] if g[0] else g[6:]
        inicio, fin = _fecha(g[0], g[1], g[2], g[5]), _fecha(g[3], g[4], g[5])
        # Sin año en el inicio, y el cierre en enero, el inicio es del año anterior.
        if inicio and fin and not g[2] and inicio > fin:
            inicio = inicio.replace(year=inicio.year - 1)
        if inicio and fin and inicio <= fin and fin >= publicado:
            return [{"plazo_id": "bopv-plazo", "inicio": inicio.isoformat(), "fin": fin.isoformat(),
                     "mas_informacion": p[:500]}], None
    for p in parrafos:
        if fechas := fechas_del_plazo(p, publicado):
            return [{"plazo_id": "bopv-plazo", "inicio": fechas[0].isoformat(), "fin": fechas[1].isoformat(),
                     "mas_informacion": p[:500]}], None
    for n, p in enumerate(parrafos):
        # El encabezado del apartado puede ser el que nombra las solicitudes.
        previo = parrafos[n - 1] if n else ""
        if _OTRO_TRAMITE.search(p) or "plazo" not in p.lower():
            continue
        if "solicitud" not in f"{p} {previo if len(previo) < 120 else ''}".lower():
            continue
        m = _CUENTA.search(p)
        if not m:
            continue
        desde = norm(m["resto"])
        cifra = m["cuanto"]
        cuanto = int(cifra) if cifra.isdigit() else 1 if cifra.lower() == "un" else _parse_number(cifra)
        otro = re.search(r"boletin oficial del estado|\bboe\b|pagina web|tablon", desde)
        if not cuanto or otro or "boletin oficial del pais vasco" not in desde:
            return [], p[:400]
        unidad = norm(m["unidad"])
        fin = (
            cierre_estimado_meses(publicado, cuanto) if unidad.startswith("mes")
            else cierre_estimado(publicado, cuanto, "hábiles" if "habil" in unidad else "naturales")
        )
        return [{
            "plazo_id": PLAZO_ESTIMADO,
            "inicio": (publicado + timedelta(days=1)).isoformat(),
            "fin": fin.isoformat(),
            "mas_informacion": "Estimado desde la publicación en el BOPV (no descuenta festivos "
                               f"autonómicos ni locales). {p}"[:500],
        }], None
    return [], None


def _numero(texto: str) -> int | None:
    limpio = texto.replace(".", "")
    return int(limpio) if limpio.isdigit() else _parse_number(texto)


def plazas(parrafos: list[str], titulo: str) -> dict[str, int | None]:
    """Total y reparto por turnos; el reparto, solo si el anuncio lo dice entero y suma."""
    nadie: dict[str, int | None] = dict.fromkeys(
        ("libres", "internas", "discapacidad_general", "discapacidad_intelectual")
    )
    destinos = [(m[1].lower(), int(m[2].replace(".", ""))) for p in parrafos if (m := _DESTINOS.match(p))]
    if destinos:
        total = sum(n for _, n in destinos)
        internas = sum(n for turno, n in destinos if "interna" in turno)
        generales = sum(int(m[1].replace(".", "")) for p in parrafos if (m := _GENERAL.match(p)))
        reservas = [(m[1].lower(), int(m[2].replace(".", ""))) for p in parrafos if (m := _RESERVA.match(p))]
        intelectual = sum(n for cual, n in reservas if "intelectual" in cual)
        otras = sum(n for cual, n in reservas if "intelectual" not in cual)
        if not internas and generales + intelectual + otras == total:
            return {"convocadas": total, "libres": generales, "internas": 0,
                    "discapacidad_general": otras, "discapacidad_intelectual": intelectual}
        return {"convocadas": total, **nadie}
    dichas = [(n, m, p) for n, p in enumerate(parrafos) if (m := _PLAZAS.match(p))]
    if len(dichas) == 1:
        n, m, p = dichas[0]
        cuantas = _numero(m["n"])
        # «Se convocan 430 plazas de la Ertzaintza, y 163 plazas de los Cuerpos de Policía Local»
        mas = [int(x.replace(".", "")) for x in re.findall(r"\by ([\d.]+) plazas\b", p)]
        if cuantas and mas:
            return {"convocadas": cuantas + sum(mas), **nadie}
        clave = norm(p)
        if cuantas and re.search(r"por el turno libre,? (?:y )?(?:en la )?modalidad de acceso general", clave):
            return {"convocadas": cuantas, **dict.fromkeys(nadie, 0), "libres": cuantas}
        # «a) Modalidad de acceso general: 82.» … «b) Modalidad de reserva para personas con discapacidad: 4.»
        general, reserva = 0, 0
        for siguiente in parrafos[n + 1 : n + 20]:
            if g := re.match(r"\w\) Modalidad de acceso general: (\d+)", siguiente):
                general = int(g[1])
            elif g := re.match(r"\w\) .*discapacidad[^:]*: (\d+)", siguiente):
                reserva = int(g[1])
        if cuantas and "turno libre" in clave and general and reserva and general + reserva == cuantas:
            return {"convocadas": cuantas, "libres": general, "internas": 0,
                    "discapacidad_general": reserva, "discapacidad_intelectual": 0}
        return {"convocadas": cuantas, **nadie}
    dicho = _TOTAL.search(titulo) or next((x for p in parrafos if (x := _TOTAL.search(p))), None) if not dichas else None
    cuantas = _numero(dicho[1]) if dicho else None
    if cuantas and "discapacidad intelectual" in norm(titulo):
        return {"convocadas": cuantas, **dict.fromkeys(nadie, 0), "discapacidad_intelectual": cuantas}
    return {"convocadas": cuantas, **nadie}


def titulacion(parrafos: list[str]) -> str:
    """Lo que dice el anuncio. Si la lista sigue en una tabla del PDF o hay dos distintas, nada."""
    leidas = []
    for n, p in enumerate(parrafos):
        m = _TITULACION.search(p)
        if not m:
            continue
        if p.endswith(":") or (n + 1 < len(parrafos) and "Véase el .PDF" in parrafos[n + 1]):
            return ""
        que = re.split(r", (?:expedid|de conformidad con|o en (?:su|condiciones))|\. ", m["que"] or m["titulo"])[0]
        que = re.sub(r"^(?:la titulaci[oó]n de |las titulaciones (?:de |(?=grado))|cualquier titulaci[oó]n de )", "", que).strip(" .")
        leidas.append(que[:1].upper() + que[1:] + ".")
    unicas = list(dict.fromkeys(leidas))
    return unicas[0][:600] if len(unicas) == 1 else ""


def euskera(parrafos: list[str]) -> str:
    """Qué euskera piden las plazas, según el párrafo que las cuenta y su reparto."""
    # Sin reparto claro (está en una tabla o en otro apartado), solo se avisa.
    aviso = "Euskera: puede exigirse en algunas plazas; está en las bases." if any(
        re.search(r"perfil(?:es)? ling", p, re.IGNORECASE) for p in parrafos) else ""
    inicio = next((n for n, p in enumerate(parrafos) if _PLAZAS.match(p)), None)
    if inicio is None:
        return aviso
    bloque = []
    for p in parrafos[inicio : inicio + 20]:
        if p.startswith("Requisitos de participación"):
            break
        bloque.append(p)
    vistos = [(m[1] or "con", m[2]) for m in _PERFIL.finditer(" ".join(bloque))]
    niveles = sorted({nivel for como, nivel in vistos if como.lower() == "con" and nivel})
    sin = any(como.lower() == "sin" for como, _ in vistos)
    if not niveles:
        return "No se exige perfil lingüístico de euskera." if sin else aviso
    cuales = " o ".join(filter(None, [", ".join(niveles[:-1]), niveles[-1]]))
    if sin:
        return f"Euskera: unas plazas exigen perfil lingüístico {cuales} y otras no."
    return f"Euskera: se exige perfil lingüístico {cuales}, según la plaza." if len(niveles) > 1 else (
        f"Euskera: se exige perfil lingüístico {cuales}.")


def tasa(parrafos: list[str]) -> dict[str, Any] | None:
    """El importe, si el anuncio solo da uno."""
    leidas = {}
    for p in parrafos:
        for m in (_TASA_GRUPO.match(p), _TASA.search(p)):
            if m:
                leidas[float(m[1].replace(",", "."))] = p
    if len(leidas) != 1:
        return None
    valor, evidencia = leidas.popitem()
    return {"valor": valor, "confianza": 1.0, "evidencia": evidencia[:300]}


def _mayuscula(texto: str) -> str:
    # «Escala X de la Administración Penitenciaria del Cuerpo Y de la Administración Penitenciaria…»
    texto = re.sub(r"(administraci[oó]n penitenciaria) del cuerpo .*", r"\1", texto.strip(" .,"), flags=re.IGNORECASE)
    return texto[:1].upper() + texto[1:]


def _sin_cola(nombre: str) -> str:
    """Hasta donde deja de decir qué puesto es."""
    return re.split(
        r",? (?:de la Administraci[oó]n (?!penitenciaria (?:del|de la comunidad))|del? la Comunidad Aut[oó]noma|de los Cuerpos de Polic[ií]a|todas ellas|"
        r"de acuerdo con|del grupo profesional|con destino en|por el turno|al servicio de|y se aprueban|"
        r"pertenecientes a)|, ?(?=por |convocad|desde|adscrit)", nombre, maxsplit=1, flags=re.IGNORECASE,
    )[0]


def nombre(titulo: str, parrafos: list[str]) -> str:
    """El puesto: «Escala de Medio Ambiente del Cuerpo Superior Facultativo», «Agente de la Escala Básica»…"""
    dichas = [m["que"] for p in parrafos if (m := _PLAZAS.match(p)) and m["que"]]
    funcional = re.search(r"\(puesto funcional de (.+?)\)", titulo)
    if funcional:
        return _mayuscula(funcional[1])[:300]
    varios = re.search(r"categor[ií]as \(varios puestos funcionales\) del grupo profesional de (.+?),? con destino", titulo)
    if varios:
        return f"{_mayuscula(varios[1])} (varios puestos)"
    if "discapacidad intelectual" in norm(titulo):
        return "Plazas para personas con discapacidad intelectual"
    policia = re.search(r"categor[ií]a de Agente .*\((Ertzaintza[^)]*)\)", titulo)
    if policia:
        return f"Agente ({policia[1]})"
    for patron in (
        r"(ascenso a la categor[ií]a de .+)", r"en la categor[ií]a de (.+)", r"acceso a la (escala .+)", r"ingreso en (?:el|la) ((?:cuerpo|escala) .+)",
        r"(?:de \d+ puestos?|del puesto) de (.+?) de la Agencia", r"categor[ií]as laborales de (.+?),",
    ):
        m = re.search(patron, titulo, re.IGNORECASE)
        if m:
            return _mayuscula(_sin_cola(m[1]))[:300]
    if len(dichas) == 1:
        return _mayuscula(_sin_cola(dichas[0]))[:300]
    return _mayuscula(re.split(r"se convocan? ", titulo)[-1])[:300]


def _grupo(nombre_: str, parrafos: list[str]) -> tuple[str | None, str | None]:
    """(grupo, de dónde sale). Lo fija la ley por el cuerpo; Osakidetza lo dice junto a la tasa."""
    clave = norm(nombre_)
    for cuerpo, grupo in _GRUPOS:
        # Los cuerpos de la Administración Penitenciaria son de otra ley.
        if cuerpo in clave and "penitenciaria" not in clave:
            return grupo, "ley"
    dichos = {m[1] for p in parrafos if (m := re.match(r"Grupo (A1|A2|B|C1|C2)\b[^:]{0,40}: ", p))}
    # Alguna orden pone «Grupo A2» junto a la tasa y pide licenciatura: no se elige.
    if len(dichos) != 1 or ("A1" not in dichos and titulacion(parrafos).startswith("Licenciad")):
        return None, None
    return dichos.pop(), "anuncio"


def _organismo(departamento: str) -> str:
    if norm(departamento).startswith("osakidetza"):
        return "Osakidetza-Servicio Vasco de Salud"
    if departamento in ("Academia Vasca de Policía y Emergencias", "Agencia Vasca del Agua"):
        return departamento
    return f"Gobierno Vasco, {departamento}" if departamento else "Gobierno Vasco"


def registro(
    acto: dict[str, Any], parrafos: list[str], plazos: tuple[list[dict[str, Any]], str | None], sufijo: str = "",
) -> dict[str, Any]:
    """Ficha con la forma de las demás. Lo que no se sabe leer queda vacío, no se supone."""
    titulo = acto["titulo"]
    # En un anexo, el puesto lo dice su apartado de plazas o su encabezado, no el título de la orden.
    puesto = nombre("", parrafos) if sufijo else nombre(titulo, parrafos)
    if sufijo and not puesto:
        puesto = _mayuscula(_sin_cola(_ANEXO_BASES.sub("", parrafos[0]).lower()))
    clave = norm(f"{titulo if not sufijo else ''} {' '.join(p for p in parrafos if _PLAZAS.match(p) or _DESTINOS.match(p))}")
    libre = "turno libre" in clave
    interna = bool(re.search(r"promocion interna|para ascenso", clave))
    grupo, origen = _grupo(puesto, parrafos)
    laboral = "personal laboral" in norm(titulo)
    raw: dict[str, Any] = {"fuente": "BOPV", "plazo_texto": plazos[1], "turnos": {},
                           "servicios": [n for cuerpo, n in _OTROS_NOMBRES if cuerpo in norm(puesto)]}
    if grupo:
        raw |= {"grupo_origen": origen, "grupos": [grupo]}
    elif laboral:
        raw["laboral"] = True
    data: dict[str, Any] = {
        "referencia": acto["referencia"] + sufijo,
        "titulo": puesto,
        "descripcion": titulo,
        "organismo": _organismo(acto["departamento"]),
        "ambito": "AUTONÓMICO",
        "comunidad": COMUNIDAD,
        "provincia": "",
        "grupo": grupo or "",
        "grupo_codigo": grupo,
        "nivel_titulacion": None,
        "cuerpo": "",
        "seleccion": "",
        "via": "Acceso libre y promoción interna" if libre and interna
        else "Promoción interna" if interna else "Acceso libre" if libre else "",
        "viagrupo": "",
        "tipo": "CONVOCATORIA",
        "plazas": plazas(parrafos, titulo if not sufijo else ""),
        "plazos": [dict(p) for p in plazos[0]],
        "fecha_publicacion": acto["publicado"].isoformat(),
        "fecha_disposicion": None,
        "diario": "BOPV",
        "boe_id": None,
        "requisitos": euskera(parrafos),
        "observaciones": "",
        "titulacion": titulacion(parrafos),
        "unidad": "",
        "codigogrupo": "",
        "disposiciones": [],
        "enlaces": {"pdf": "", "info": acto["url"], "pruebas": "", "web": ""},
        "raw": raw,
        "source": {"name": "BOPV - Open Data Euskadi", "url": acto["url"]},
    }
    data["search_text"] = search_text(data)
    return data


def _anexos(parrafos: list[str]) -> list[list[str]]:
    """Cada anexo con las bases de un proceso, hasta el anexo siguiente."""
    cortes = [n for n, p in enumerate(parrafos) if _ANEXO.match(p)] + [len(parrafos)]
    return [
        parrafos[a:b] for a, b in zip(cortes, cortes[1:], strict=False) if _ANEXO_BASES.match(parrafos[a])
    ]


def fichas_de(acto: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Fichas de un anuncio, una por proceso, con su análisis."""
    comun = plazo(acto["parrafos"], acto["publicado"])
    anexos = _anexos(acto["parrafos"])
    if not anexos:
        partes = [("", acto["parrafos"])]
    else:
        partes = [(f"-{n}", anexo) for n, anexo in enumerate(anexos, start=1)]
    salida = []
    for sufijo, parrafos in partes:
        ficha = registro(acto, parrafos, comun, sufijo)
        salida.append((ficha, {
            "extraido": {"tasa": tasa(parrafos)}, "warnings": [],
            "fuente": {"tipo": "bopv", "url": acto["url"]},
        }))
    return salida


# --- Cambios posteriores --------------------------------------------------------------------------


def _citadas(titulo: str) -> set[date]:
    """Fechas de las disposiciones que cita un cambio, sin la suya (la primera)."""
    fechas = [
        _fecha(d, m, a) for d, m, a in
        re.findall(rf"(?:orden|resoluci[oó]n(?: \d+/\d+)?),? de {_FECHA}", titulo, re.IGNORECASE)
    ]
    return {f for f in fechas if f}


def _palabras(titulo: str) -> set[str]:
    """Lo que se convoca, para distinguir dos órdenes del mismo día."""
    return set(re.findall(r"[a-z0-9]{4,}", norm(re.split(r"se convocan? |se aprueban las bases ", titulo)[-1])))


def _mismo(cambio: str, original: str) -> bool:
    suyas, otras = _palabras(cambio), _palabras(original)
    return len(suyas & otras) >= 0.7 * len(otras)


def _dia_es(dia: date) -> str:
    return f"{dia:%d/%m/%Y}"


def _plazo_nuevo(acto: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """El párrafo que abre otro plazo y ese plazo. Los antecedentes también lo nombran, sin fechas."""
    for p in acto["parrafos"]:
        if _NUEVO_PLAZO.search(p) and (plazos := plazo([p], acto["publicado"])[0]):
            return p, plazos
    return "", []


def reapertura(acto: dict[str, Any]) -> dict[str, Any] | None:
    """Ficha de un cambio que abre un plazo nuevo, cuando la convocatoria es anterior a lo que se lee.

    Solo dice el puesto y el plazo: lo demás está en la convocatoria original."""
    parrafo, plazos = _plazo_nuevo(acto)
    if not plazos:
        return None
    abierto = (plazos, None)
    ficha = registro({**acto, "parrafos": []}, [], abierto)
    m = re.search(r"proceso selectivo de acceso a la (escala .+?) desde el", parrafo, re.IGNORECASE)
    if m:
        ficha["titulo"] = _mayuscula(m[1])
        grupo, origen = _grupo(ficha["titulo"], [])
        if grupo:
            ficha |= {"grupo": grupo, "grupo_codigo": grupo}
            ficha["raw"] |= {"grupo_origen": origen, "grupos": [grupo]}
    ficha["observaciones"] = (
        f"El BOPV del {_dia_es(acto['publicado'])} modifica esta convocatoria y abre un plazo nuevo. "
        "Las plazas y los requisitos están en la convocatoria original."
    )
    ficha["raw"]["plazo_reabierto"] = True
    ficha["search_text"] = search_text(ficha)
    return ficha


def _anotar(ficha: dict[str, Any], acto: dict[str, Any]) -> None:
    """Aviso y enlace de un cambio. No se aplica al texto: si toca las plazas, dejan de darse."""
    nota = f"El BOPV publicó un cambio el {_dia_es(acto['publicado'])} ({acto['referencia']}): compruébalo."
    abierto = _plazo_nuevo(acto)[1]
    if abierto and all(p["fin"] < abierto[0]["fin"] for p in ficha["plazos"]):
        ficha["plazos"] = abierto
        ficha["raw"]["plazo_reabierto"] = True
        nota += " Abre un plazo nuevo."
    if any(re.search(r"\bplazas\b", p, re.IGNORECASE) for p in acto["parrafos"]):
        ficha["plazas"] = dict.fromkeys(ficha["plazas"])
        nota += " Puede cambiar el número de plazas."
    ficha["observaciones"] = f"{ficha['observaciones']} {nota}".strip()
    ficha["disposiciones"].append({
        "id": acto["referencia"], "descripcion": acto["titulo"], "fuente": "BOPV", "fecha_disposicion": None,
        "fecha_publicacion": acto["publicado"].isoformat(), "mas_informacion": acto["url"],
    })
    ficha["search_text"] = search_text(ficha)


def construir(actos: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[str]]:
    """Fichas y análisis de los anuncios leídos, con sus cambios posteriores."""
    fichas: list[dict[str, Any]] = []
    analisis: dict[str, dict[str, Any]] = {}
    avisos: list[str] = []
    suyas: dict[str, list[dict[str, Any]]] = {}
    actos = sorted({a["referencia"]: a for a in actos}.values(), key=lambda a: a["referencia"])
    convocan = [a for a in actos if es_convocatoria(a["titulo"])]
    for acto in convocan:
        try:
            leidas = fichas_de(acto)
            suyas[acto["referencia"]] = [f for f, _ in leidas]
            analisis |= {f["referencia"]: a for f, a in leidas}
        except Exception as error:  # noqa: BLE001 - un anuncio raro no debe tumbar el resto
            avisos.append(f"BOPV: no se pudo leer {acto['referencia']} ({type(error).__name__})")
    for cambio in (a for a in actos if es_cambio(a["titulo"])):
        citadas = _citadas(cambio["titulo"])
        originales = [
            a for a in convocan
            if a["dispuesto"] in citadas and a["departamento"] == cambio["departamento"]
            and a["publicado"] <= cambio["publicado"] and _mismo(cambio["titulo"], a["titulo"]) and suyas.get(a["referencia"])
        ]
        if not originales:
            ficha = reapertura(cambio)
            if ficha:
                suyas[cambio["referencia"]] = [ficha]
            continue
        texto = norm(" ".join([cambio["titulo"], *cambio["parrafos"]]))
        for original in originales:
            todas = suyas[original["referencia"]]
            if re.search(r"(?:deja\w*|queda\w*) sin efecto la (?:orden|resoluci[oó]n)", cambio["titulo"], re.IGNORECASE):
                suyas[original["referencia"]] = []
                continue
            # Si nombra alguna escala, solo a esas; si no, a todas.
            for ficha in [f for f in todas if norm(f["titulo"]) in texto] or todas:
                _anotar(ficha, cambio)
    for grupo in suyas.values():
        fichas += grupo
    return fichas, {f["referencia"]: analisis[f["referencia"]] for f in fichas if f["referencia"] in analisis}, avisos


def sincronizar(
    fetcher: Fetcher, desde: date, hasta: date,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[str]]:
    """Fichas, análisis por referencia y avisos. Un fallo del BOPV nunca impide publicar el BOE."""
    actos: list[dict[str, Any]] = []
    avisos: list[str] = []
    dia = hasta.replace(day=1)
    while dia >= desde.replace(day=1):
        try:
            actos += [a for a in actos_del_mes(fetcher, dia.year, dia.month) if desde <= a["publicado"] <= hasta]
        except OposicionesError as error:
            avisos.append(f"BOPV: no se pudo leer {dia:%m/%Y} ({error})")
        dia = (dia - timedelta(days=1)).replace(day=1)
    fichas, analisis, otros = construir(actos)
    return fichas, analisis, avisos + otros
