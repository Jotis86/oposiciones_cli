"""Convocatorias del Boletín Oficial de la Junta de Andalucía (BOJA), para la web.

La Junta lo publica en una API sin clave, con licencia CC BY 4.0
(https://www.juntadeandalucia.es/datosabiertos/portal/dataset/boja-disposiciones-del-ano-2026).
Se leen los títulos de cada día y solo se pide el texto de los que son una convocatoria.

Una resolución de la Junta convoca muchas especialidades o categorías, con sus plazas en una tabla: sale una
ficha por fila. Quedan fuera bolsas, contratos de proyectos, puestos directivos, traslados y lo reservado a
la plantilla de una agencia; las universidades, porque ya salen en el BOE, y los cuerpos docentes.
"""

from __future__ import annotations

import html
import json
import re
from datetime import date, timedelta
from difflib import SequenceMatcher
from itertools import takewhile
from typing import Any

from .. import config
from ..errors import ApiChangedError, OposicionesError
from ..http import Fetcher
from ..normalize import clean_text, norm, search_text
from ..plazos import PLAZO_ESTIMADO, cierre_estimado, cierre_estimado_meses, fechas_del_plazo
from .bopv import _citadas, _dia_es, _fecha, _mayuscula, _mismo
from .pdf import _parse_number

COMUNIDAD = "ANDALUCÍA"
_ID = re.compile(r"disposition\.(\d{4})\.(\d+)\.(\d+)")
_POR_PAGINA = 100
_MAX_PAGINAS = 5
# Los boletines de los últimos días pueden cambiar (se añaden extraordinarios); los demás, no.
_DIAS_RECIENTES = 4

_CONVOCA = re.compile(r"se convocan?\b|convocatoria|se aprueban(?: y publican)? las bases", re.IGNORECASE)
_PROCESO = re.compile(
    r"procesos? (?:selectivos?|de selecci[oó]n)|procedimiento[^,]{0,30} de concurso, por el sistema de acceso libre|"
    r"pruebas selectivas|concurso[- ]oposici[oó]n|oposici[oó]n libre|indefinid|\bfij[oa]s?\b|"
    r"cobertura (?:definitiva )?de|cubrir de manera definitiva", re.IGNORECASE,
)
_NO = re.compile(
    r"libre designaci[oó]n|se adjudica|\blistas?\b|listado|relaci[oó]n (?:definitiva|provisional|de|complementaria)|"
    r"cargos? intermedi|traslado|provisi[oó]n de puestos|directiv[oa]|alta direcci[oó]n|gerente|(?<!para la )(?<!en la )jefatur|"
    r"\bjef[ea](?:/a)? de (?:servicio|secci|unidad|departamento|equipo)|encargo complementario|inspecci[oó]n (?:central|general)|"
    r"inspector|"
    r"supervis|titular de la direcci|tribunal|comisi[oó]n(?:es)? de (?:selecci|servicio)|[oó]rgano de selecci|se declara|se resuelve|"
    r"se nombra|nombramiento|admitid|relaci[oó]n de aspirantes|personas seleccionadas|personal seleccionado|se ofertan?|se pone fin|"
    r"se publica (?:el|la)|resultado|sorteo|temporal|sustituci|interin|eventual|contratos laborales|proyectos? espec|"
    r"investigador|\bbecas?\b|pr[aá]cticas|idiomas|certificaci|provisi[oó]n interna|cobertura por promoci[oó]n interna|"
    r"pruebas de acceso a|\bcurso de|\belenco\b|cuerpos? de (?:profesor|catedr[aá]tic|maestr|inspectores)|profesorado|asesor[ea]s|"
    r"bolsas? de|bolsa [uú]nica|se dispone el cumplimiento|estancias",
    re.IGNORECASE,
)
_CAMBIA = re.compile(
    r"correcci[oó]n de err[a-z]+|se modifican?|se rectifica|se ampl[ií]a|se deja sin efecto|se corrigen?", re.IGNORECASE
)
_RESERVADO = re.compile(r"proceso selectivo est[aá] reservado al personal|convocatoria reservada al personal", re.IGNORECASE)

_CODIGO = re.compile(r"(A1|A2|C1|C2|B)\d?\.?(\d{4})")
_NADA = re.compile(r"[-–—]+")
_UNIDAD = r"d[ií]as h[aá]biles|d[ií]as naturales|mes(?:es)?"
_CUENTA = re.compile(rf"\b(?P<cuanto>\d+|[a-záéíóú]+)(?: \(\d+\))? (?P<unidad>{_UNIDAD})\b(?P<resto>.{{0,220}})", re.IGNORECASE)
_ENTRE = re.compile(
    r"(?:desde|comenzando|del) (?:el )?(?:d[ií]a )?(\d{1,2}) de ([a-z]+)(?: de (\d{4}))?,? (?:hasta|al) (?:el )?(?:d[ií]a )?"
    r"(\d{1,2}) de ([a-z]+) de (\d{4})", re.IGNORECASE,
)
_OTRO_TRAMITE = re.compile(
    r"recurso(?!s humanos)|reclamaci|alegaci|subsan|exclu[iy]|relaci[oó]n (?:provisional|definitiva)|lista (?:provisional|definitiva)|demanda|"
    r"\bresolver\b|a la finalizaci[oó]n del plazo", re.IGNORECASE,
)
_AMPLIA = re.compile(r"ampliar en (?P<n>un|\d+|[a-z]+)(?: \(\d+\))? d[ií]as? (?P<tipo>h[aá]bil|natural)", re.IGNORECASE)
_NUMERO_PLAZAS = re.compile(
    r"\b(?P<n>\d[\d.]*|una?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|[a-z]+(?: y [a-z]+)?)(?: \(\d+\))? "
    r"(?:nuev[oa]s? )?(?:plazas?|puestos?|vacantes?)\b", re.IGNORECASE,
)
_TASA = re.compile(r"\btasa\b.{0,120}?\b(\d+[.,]\d{2}) euros", re.IGNORECASE)
_POSESION = re.compile(
    r"^(?:[\w.)-]{1,8} )?(?:RTI\. )?Estar en posesi[oó]n (?:o en condiciones de obtener )?(?:de una? |del? )?(?:correspondiente )?"
    r"(?:la |el )?(?P<que>(?:t[ií]tulo|titulaci[oó]n|nivel de formaci[oó]n) .+)", re.IGNORECASE,
)


# --- Lectura de la API --------------------------------------------------------------------------


def _limpio(trozo: str) -> str:
    return clean_text(html.unescape(re.sub(r"<[^>]+>", " ", trozo)))


def _dia(texto: Any) -> date:
    dia, mes, anio = str(texto).split("/")
    return date(int(anio), int(mes), int(dia))


def _json(cuerpo: bytes) -> Any:
    try:
        return json.loads(cuerpo)
    except ValueError as error:
        raise ApiChangedError("la API del BOJA no devuelve JSON") from error


def parse_calendario(cuerpo: bytes) -> list[date]:
    """Días con boletín. Los demás, la API los contesta con un error."""
    try:
        return sorted({_dia(fila[1]) for fila in _json(cuerpo)["rows"]})
    except (KeyError, TypeError, ValueError, IndexError) as error:
        raise ApiChangedError(f"el calendario del BOJA no tiene la forma esperada ({error})") from error


def parse_titulos(cuerpo: bytes) -> dict[str, Any]:
    datos = _json(cuerpo)
    try:
        actos = [
            {"id": str(r["id"]), "publicado": _dia(r["date"]), "titulo": clean_text(r["summaryNoHtml"]),
             "organismo": clean_text(r.get("organisation")), "seccion": str(r.get("titleSec") or "")}
            for r in datos["results"]
        ]
        if not all(_ID.fullmatch(str(a["id"])) for a in actos):
            raise ValueError("identificador desconocido")
        return {"total": int(datos["total_hits"]), "actos": actos}
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ApiChangedError(f"la lista del BOJA no tiene la forma esperada ({error})") from error


def parse_texto(cuerpo: bytes) -> dict[str, Any]:
    """Párrafos y tablas de un anuncio, en su orden, y el día de la resolución."""
    datos = _json(cuerpo)
    try:
        acto = datos["results"][0]
        cuerpo_html = acto["body"]
        firmado = str(acto.get("dateDispositionUTC") or "")[:10]
        dispuesto = date.fromisoformat(firmado) if firmado else None
        bloques: list[Any] = []
        for trozo in re.split(r"(<table.*?</table>)", cuerpo_html, flags=re.DOTALL | re.IGNORECASE):
            if trozo[:6].lower() == "<table":
                bloques.append([
                    [_limpio(c) for c in re.findall(r"<t[dh]\b.*?</t[dh]>", fila, re.DOTALL)]
                    for fila in re.findall(r"<tr\b.*?</tr>", trozo, re.DOTALL)
                ])
            else:
                bloques += [p for p in map(_limpio, re.split(r"</p>", trozo)) if p]
        return {"bloques": bloques, "dispuesto": dispuesto}
    except (KeyError, TypeError, ValueError, IndexError) as error:
        raise ApiChangedError(f"un anuncio del BOJA no tiene la forma esperada ({error})") from error


def titulos_del_dia(fetcher: Fetcher, dia: date, hoy: date) -> list[dict[str, Any]]:
    """Títulos de un día. De día en día: al pasar páginas de varios, la API repite unos y se salta otros."""
    ttl = config.TTL_BOE_SUMARIO if (hoy - dia).days <= _DIAS_RECIENTES else config.TTL_BOE_DOC
    actos: dict[str, dict[str, Any]] = {}
    # Las páginas empiezan en la 0.
    for pagina in range(_MAX_PAGINAS):
        leido = fetcher.get(
            config.BOJA_TITULOS.format(dia=dia.isoformat(), pagina=pagina, por_pagina=_POR_PAGINA),
            source="boja", ttl=ttl, timeout=40, validate=parse_titulos,
        ).parsed
        actos |= {a["id"]: a for a in leido["actos"]}
        if (pagina + 1) * _POR_PAGINA >= leido["total"]:
            break
    return list(actos.values())


# --- Qué entra ----------------------------------------------------------------------------------


def _es_de_la_junta(acto: dict[str, Any]) -> bool:
    """Autoridades y personal, sin las universidades (salen en el BOE)."""
    return acto["seccion"].startswith("2") and "universidades" not in norm(acto["organismo"]).split(",")[0].split()[:1]


def es_convocatoria(titulo: str) -> bool:
    return bool(
        _CONVOCA.search(titulo) and _PROCESO.search(titulo) and not _NO.search(titulo) and not _CAMBIA.search(titulo)
    )


def es_cambio(titulo: str) -> bool:
    return bool(_CAMBIA.search(titulo) and _PROCESO.search(titulo) and not _NO.search(_CAMBIA.sub("", titulo)))


# --- Datos de una ficha ---------------------------------------------------------------------------


def _parrafos(bloques: list[Any]) -> list[str]:
    return [b for b in bloques if isinstance(b, str)]


def _cuantos(texto: str) -> int | None:
    limpio = texto.lower().replace(".", "")
    if limpio.isdigit():
        return int(limpio)
    return 1 if limpio in ("un", "una") else _parse_number(limpio)


def plazo(parrafos: list[str], publicado: date) -> tuple[list[dict[str, Any]], str | None]:
    """Plazo de solicitudes: (plazos, frase del anuncio si no se puede calcular el cierre)."""
    for parrafo in parrafos:
        if fechas := fechas_del_plazo(parrafo, publicado):
            return [{"plazo_id": "boja-plazo", "inicio": fechas[0].isoformat(), "fin": fechas[1].isoformat(),
                     "mas_informacion": fechas[2][:500]}], None
    sin_calcular = None
    for n, parrafo in enumerate(parrafos):
        # El apartado puede ir en el título de encima, o la frase venir partida en dos párrafos.
        previo = parrafos[n - 1] if n and (len(parrafos[n - 1]) < 90 or parrafo[:1].islower()) else ""
        # Por frases: el mismo párrafo puede hablar después de recursos o subsanaciones.
        for frase in re.split(r"(?<=[a-z)])(?<!mo)(?<!ma)(?<!Sr)(?<!Sra)\. (?=[A-Z])", parrafo):
            clave = norm(f"{previo} {frase}")
            de_solicitudes = re.search(r"presentaci|presentar|solicitud", clave) or re.match(r"plazo:? \d", norm(frase))
            if "plazo" not in clave or not de_solicitudes or _OTRO_TRAMITE.search(frase):
                continue
            if m := _ENTRE.search(frase):
                inicio, fin = _fecha(m[1], m[2], m[3], m[6]), _fecha(m[4], m[5], m[6])
                if inicio and fin and inicio <= fin and fin >= publicado:
                    return [{"plazo_id": "boja-plazo", "inicio": inicio.isoformat(), "fin": fin.isoformat(),
                             "mas_informacion": frase[:500]}], None
            m = _CUENTA.search(frase)
            cuanto = _cuantos(m["cuanto"]) if m else None
            if not m or not cuanto:
                continue
            desde = norm(m["resto"])
            otro = re.search(r"portal|pagina web|\bweb\b|tablon|boletin oficial del estado|\bboe\b", desde.split("boja")[0]
                             .split("boletin oficial de la junta")[0])
            if otro:
                return [], frase[:400]
            if not re.search(r"boletin oficial de la junta|\bboja\b|publicacion del? (?:esta|la presente|este|presente) (?:convocatoria|anuncio)",
                             desde):
                sin_calcular = sin_calcular or frase[:400]
                continue
            unidad = norm(m["unidad"])
            fin = (
                cierre_estimado_meses(publicado, cuanto) if unidad.startswith("mes")
                else cierre_estimado(publicado, cuanto, "hábiles" if "habil" in unidad else "naturales")
            )
            return [{
                "plazo_id": PLAZO_ESTIMADO, "inicio": (publicado + timedelta(days=1)).isoformat(), "fin": fin.isoformat(),
                "mas_informacion": "Estimado desde la publicación en el BOJA (no descuenta festivos autonómicos ni "
                                   f"locales). {frase}"[:500],
            }], None
    return [], sin_calcular


def _cifras(celdas: list[str]) -> list[int]:
    """Las primeras celdas que son un número o un guion."""
    salida = []
    for celda in celdas:
        if _NADA.fullmatch(celda):
            salida.append(0)
        elif re.fullmatch(r"\d{1,3}(?:\.\d{3})*|\d+", celda):
            salida.append(int(celda.replace(".", "")))
        else:
            break
    return salida


def _reparto(cifras: list[int], intelectual: bool = False) -> dict[str, int | None]:
    """Total, turno general y cupos de discapacidad; el reparto, solo si suma."""
    nadie: dict[str, int | None] = dict.fromkeys(("libres", "internas", "discapacidad_general", "discapacidad_intelectual"))
    total = cifras[0]
    if intelectual and len(cifras) == 1:
        return {"convocadas": total, **dict.fromkeys(nadie, 0), "discapacidad_intelectual": total}
    if len(cifras) > 2 and sum(cifras[1:]) == total:
        return {"convocadas": total, "libres": cifras[1], "internas": 0,
                "discapacidad_general": sum(cifras[2:]), "discapacidad_intelectual": 0}
    return {"convocadas": total, **nadie}


def _frase(texto: str) -> str:
    """Los nombres de las tablas van en mayúsculas."""
    return _mayuscula(texto.lower() if re.match(r"[A-ZÁÉÍÓÚÜÑ]{3,}\b", texto) else texto)


def _nombre_de_fila(cuerpo: str, puesto: str, es_cuerpo: bool) -> str:
    puesto = re.sub(r"^B\.F\. ", "Bombero/a forestal, ", puesto)
    puesto = re.sub(r",? esp\. ", ", especialidad ", _frase(puesto))
    if cuerpo:
        return f"{_frase(cuerpo)}, especialidad {puesto}"
    return f"Cuerpo {puesto[0].lower()}{puesto[1:]}" if es_cuerpo and not puesto.startswith("Cuerpo") else puesto


_TODO_RESERVADO: dict[str, int | None] = {"libres": 0, "internas": 0, "discapacidad_general": 0, "discapacidad_intelectual": 0}


def filas(bloques: list[Any], intelectual: bool = False) -> list[dict[str, Any]]:
    """Cada especialidad o categoría de las tablas de plazas, con lo que diga su fila."""
    salida: dict[str, dict[str, Any]] = {}
    previo = ""
    for bloque in bloques:
        if isinstance(bloque, str):
            previo = bloque
            continue
        cabecera = norm(" ".join(bloque[0])) if bloque else ""
        # «Puesto | Número de puestos»: la que sigue a la reserva dice las de personas con discapacidad.
        sencilla = bool(re.fullmatch(r"puesto numero de puestos", cabecera))
        reservada = sencilla and "personas con discapacidad" in norm(previo)
        if "adicional" in norm(previo) or not (sencilla or re.search(r"\btotal\b|plazas convocadas", cabecera)):
            continue
        cuerpo = bloque[0][0] if re.match(r"cuerpo (?!y )", norm(bloque[0][0])) else ""
        for fila in bloque[1:]:
            codigo = _CODIGO.fullmatch(fila[0]) if len(fila) > 2 else None
            if not codigo and not sencilla and not re.match(r"categoria", cabecera):
                continue
            puesto, resto = (fila[1], fila[2:]) if codigo else (fila[0], fila[1:])
            cifras = _cifras(resto)
            if not puesto or not cifras or norm(puesto) == "total":
                continue
            if puesto in salida:
                if reservada and cifras[0] == salida[puesto]["plazas"]["convocadas"]:
                    salida[puesto]["plazas"] |= _TODO_RESERVADO | {"discapacidad_general": cifras[0]}
                continue
            tasa = re.fullmatch(r"(\d+)[.,](\d{2})", fila[-1]) if codigo else None
            salida[puesto] = {
                "codigo": fila[0] if codigo else "", "grupo": codigo[1] if codigo else None,
                "nombre": _nombre_de_fila(cuerpo, puesto, "cuerpo y especialidad" in cabecera),
                "puesto": puesto, "plazas": _reparto(cifras, intelectual)
                | (_TODO_RESERVADO | {"discapacidad_general": cifras[0]} if reservada else {}),
                "tasa": float(f"{tasa[1]}.{tasa[2]}") if tasa else None,
            }
    return list(salida.values())


def _raices(texto: str) -> list[str]:
    return [p for p in re.findall(r"[a-z]{3,}", norm(texto)) if p not in ("del", "los", "las")]


def titulacion_de(fila: dict[str, Any], bloques: list[Any]) -> str:
    """La titulación de una especialidad (por su código) o de una categoría (por su nombre)."""
    texto = " ".join(_parrafos(bloques))
    if fila["codigo"]:
        # Alguna tabla se come el punto: «A12028» por «A1.2028».
        codigo = rf"{re.escape(fila['codigo'][:-4].rstrip('.'))}\.?{fila['codigo'][-4:]}"
        m = re.search(rf"C[oó]digo: {codigo}\.? Titulaci[oó]n(?:es)? de acceso: (.+?)\.? Comisi[oó]n de Selecci[oó]n",
                      texto, re.IGNORECASE)
        return m[1].strip(" .")[:600] + "." if m else ""
    for tabla in (b for b in bloques if not isinstance(b, str) and b and re.search(r"titulaci", norm(" ".join(b[0])))):
        for celdas in tabla[1:]:
            if len(celdas) == 2 and _raices(celdas[0]) == _raices(fila["puesto"]):
                return celdas[1][:600]
    for parrafo in _parrafos(bloques):
        categoria, dos_puntos, pedida = parrafo.partition(": ")
        if dos_puntos and parrafo.startswith("- ") and _raices(categoria) == _raices(fila["puesto"]):
            return pedida[:600]
    return ""


def titulacion(parrafos: list[str], un_puesto: bool = True) -> str:
    """La que piden las bases. Con dos distintas, nada; una lista de títulos solo vale si hay un único puesto."""
    listas = set()
    for n, parrafo in enumerate(parrafos):
        if re.search(r"en posesi[oó]n de (?:una|alguna) de las siguientes titulaciones.{0,40}:$", parrafo, re.IGNORECASE):
            opciones = list(takewhile(lambda p: p[:2] in ("- ", "• "), parrafos[n + 1:]))
            listas.add(tuple(p[2:].strip(" .") for p in opciones))
    if un_puesto and len(listas) == 1 and (opciones := list(listas.pop())):
        caben = [o for n, o in enumerate(opciones) if len("; ".join(opciones[: n + 1])) < 560]
        return f"Una de estas: {'; '.join(caben)}{'; y otras' if len(caben) < len(opciones) else ''}."
    leidas = {m["que"] for p in parrafos if (m := _POSESION.match(p)) and not re.search(r"extranjer|conducir", p)}
    if listas or len(leidas) != 1 or (que := leidas.pop()).endswith(":"):
        return ""
    if re.search(r"anexo|exigida|requerida|correspondiente a la especialidad", que, re.IGNORECASE):
        return ""
    return _mayuscula(re.split(r"\. (?=[A-Z])", que)[0])[:600] + "."


def tasa(parrafos: list[str]) -> dict[str, Any] | None:
    leidas = {float(m[1].replace(",", ".")): p for p in parrafos if (m := _TASA.search(p))}
    if len(leidas) != 1:
        return None
    valor, evidencia = leidas.popitem()
    return {"valor": valor, "confianza": 1.0, "evidencia": evidencia[:300]}


def _sin_cola(nombre: str) -> str:
    return re.split(
        r",? (?:correspondientes? a|en el [aá]mbito|incluid[oa]s? en|de car[aá]cter (?:indefinido|fijo)|adscrit[oa]s? a|"
        r"mediante|por el sistema|por la que|para el [aá]mbito|para el Servicio|para los Servicios|de esta |de la Agencia|"
        r"(?:en|para) la Jefatura|en (?:la|el) (?:Gerencia|Direcci[oó]n|Servicio Andaluz)|para plazas reservadas)|, (?=(?:de|del|en) (?:la|el)? ?(?:Parlamento|Agencia))",
        nombre, maxsplit=1, flags=re.IGNORECASE,
    )[0]


def nombre(titulo: str) -> str:
    """El puesto, sacado del título cuando no hay tabla."""
    for patron in (
        r"\bpuesto: (.+)",
        r"ingreso(?:, por el sistema[^,]*,)? en (?:el|la|los) ((?:cuerpo|escala) .+)",
        r"categor[ií]as? profesional(?:es)? (?:de |«)(.+?)(?:»|$)",
        r"categor[ií]as? de (.+)",
        r"(?:plazas?|puestos?)(?: de trabajo)?(?: vacantes?)?(?: (?:fij[oa]s?|indefinid[oa]s?|discontinu[oa]s?))* (?:de |del )(?!nueva|personal eventual)(.+)",
        r"puesto(?: con car[aá]cter indefinido)?, de (?:una? |un/a )?(.+)",
    ):
        if m := re.search(patron, titulo, re.IGNORECASE):
            return _mayuscula(_sin_cola(m[1]))[:300]
    return _mayuscula(_sin_cola(re.split(r"por (?:la|el) que ", titulo)[-1]))[:300]


_CANTIDAD = r"una?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez"
_VARIOS = re.compile(
    rf"\b(?P<n>{_CANTIDAD}) (?:plazas?|puestos?) (?:de trabajo )?de (?P<que>.+?)"
    rf"(?=(?:,| y) (?:{_CANTIDAD}) (?:plazas?|puestos?)\b|[,.]?$)", re.IGNORECASE,
)
_PUESTO_CON_REFERENCIA = re.compile(r"puesto de car[aá]cter indefinido de (?P<que>.+?) \([A-Z]+\d*-\d+\)", re.IGNORECASE)


def varios(titulo: str, parrafos: list[str]) -> list[dict[str, Any]]:
    """Puestos distintos que el título o el primer apartado nombran uno a uno."""
    leidos = [(m["que"], _cuantos(m["n"])) for m in _VARIOS.finditer(titulo)]
    if len(leidos) < 2:
        convoca = next((p for p in parrafos if re.search(r"convocar un proceso selectivo", p, re.IGNORECASE)), "")
        leidos = [(m["que"], 1) for m in _PUESTO_CON_REFERENCIA.finditer(convoca)]
    nadie: dict[str, int | None] = dict.fromkeys(("libres", "internas", "discapacidad_general", "discapacidad_intelectual"))
    return [{"codigo": "", "grupo": None, "nombre": _mayuscula(que), "puesto": que, "tasa": None,
             "plazas": {"convocadas": cuantas, **nadie}} for que, cuantas in leidos]


def plazas_del_titulo(titulo: str, parrafos: list[str]) -> int | None:
    for texto in (titulo, *(p for p in parrafos if re.search(r"se convocan? |para cubrir|n[uú]mero de plazas", p, re.IGNORECASE))):
        if m := re.search(r"n[uú]mero de plazas: (\d+)", texto, re.IGNORECASE):
            return int(m[1])
        if (m := _NUMERO_PLAZAS.search(texto)) and (n := _cuantos(m["n"])):
            return n
    return None


def _organismo(acto: dict[str, Any]) -> str:
    propio = acto["organismo"]
    if re.match(r"(?:Parlamento|C[aá]mara de Cuentas|Defensor)", propio):
        return propio
    m = re.search(
        r"\bde (?:la|el) ((?:Agencia|Empresa P[uú]blica|Sociedad Andaluza|Fundaci[oó]n|Instituto|Servicio Andaluz)[^,]*?)"
        r"(?: \([^)]*\))?(?:,| por (?:la|el) que)", acto["titulo"],
    )
    return m[1] if m else f"Junta de Andalucía, {propio}" if propio else "Junta de Andalucía"


def _referencia(acto: dict[str, Any]) -> tuple[str, str]:
    m = _ID.fullmatch(acto["id"])
    if not m:
        raise ValueError("identificador desconocido")
    return f"BOJA-{m[1]}-{m[2]}-{m[3]}", f"https://www.juntadeandalucia.es/boja/{m[1]}/{m[2]}/{m[3]}"


def fichas_de(acto: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Fichas de un anuncio con su análisis: una por especialidad o categoría, o una sola."""
    titulo, bloques = acto["titulo"], acto["bloques"]
    parrafos = _parrafos(bloques)
    clave = norm(titulo)
    if _RESERVADO.search(" ".join(parrafos[:60])):
        return []
    plazos, plazo_texto = plazo(parrafos, acto["publicado"])
    referencia, url = _referencia(acto)
    intelectual = "discapacidad intelectual" in clave
    interna = bool(re.search(r"promocion interna|concurso de promocion", clave))
    # Un cuerpo o una escala es de funcionarios; el SAS, personal estatutario.
    laboral = not re.search(r"\b(?:cuerpos?|escala)\b|servicio andaluz de salud", clave) and bool(
        re.search(r"personal laboral|indefinid|\bfij[oa]s?\b|convenio colectivo", norm(f"{titulo} {' '.join(parrafos)}"))
    )
    libre = not intelectual and any(
        re.search(r"(?:acceso|turno|oposicion|concurso de) libre", norm(p)) for p in
        (titulo, *(p for p in parrafos if re.search(r"convoca|tienen por objeto|para cubrir", p, re.IGNORECASE)))
    )
    comun = tasa(parrafos)
    partes = filas(bloques, intelectual) or varios(titulo, parrafos)
    if not partes:
        total = plazas_del_titulo(titulo, parrafos)
        vacias: dict[str, int | None] = dict.fromkeys(("libres", "internas", "discapacidad_general", "discapacidad_intelectual"))
        grupo = re.search(r"\bsubgrupo (A1|A2|C1|C2)\b", titulo)
        partes = [{"codigo": "", "grupo": grupo[1] if grupo else None, "nombre": nombre(titulo), "puesto": "",
                   "plazas": {"convocadas": total, **vacias}, "tasa": None}]
    # Si la misma titulación vale para todas las categorías, está en las bases y no en una tabla.
    general = titulacion(parrafos, un_puesto=len(partes) == 1)
    salida = []
    for n, parte in enumerate(partes, start=1):
        cifras = dict(parte["plazas"])
        if interna:
            # La tabla dice «turno general», pero toda la convocatoria es de promoción interna.
            cifras |= {"internas": cifras["libres"], "libres": 0 if cifras["libres"] is not None else None}
        grupo_ = parte["grupo"]
        raw: dict[str, Any] = {"fuente": "BOJA", "plazo_texto": plazo_texto, "turnos": {}, "servicios": []}
        if grupo_:
            raw |= {"grupo_origen": "anuncio", "grupos": [grupo_]}
        elif laboral:
            raw["laboral"] = True
        ficha: dict[str, Any] = {
            "referencia": referencia + (f"-{n}" if len(partes) > 1 else ""),
            "titulo": parte["nombre"],
            "descripcion": titulo,
            "organismo": _organismo(acto),
            "ambito": "AUTONÓMICO",
            "comunidad": COMUNIDAD,
            "provincia": "",
            "grupo": grupo_ or "",
            "grupo_codigo": grupo_,
            "nivel_titulacion": None,
            "cuerpo": "",
            "seleccion": "",
            "via": "Promoción interna" if interna
            else "Acceso libre" if libre or cifras["libres"] else "",
            "viagrupo": "",
            "tipo": "CONVOCATORIA",
            "plazas": cifras,
            "plazos": [dict(p) for p in plazos],
            "fecha_publicacion": acto["publicado"].isoformat(),
            "fecha_disposicion": None,
            "diario": "BOJA",
            "boe_id": None,
            "requisitos": "Reservada a personas con discapacidad intelectual." if intelectual else "",
            "observaciones": "",
            "titulacion": titulacion_de(parte, bloques) or general if parte["puesto"] else general,
            "unidad": "",
            "codigogrupo": "",
            "disposiciones": [],
            "enlaces": {"pdf": "", "info": url, "pruebas": "", "web": ""},
            "raw": raw,
            "source": {"name": "BOJA - Junta de Andalucía", "url": url},
        }
        ficha["search_text"] = search_text(ficha)
        suya = parte["tasa"]
        salida.append((ficha, {
            "extraido": {"tasa": {"valor": suya, "confianza": 1.0, "evidencia": ""} if suya else comun}, "warnings": [],
            "fuente": {"tipo": "boja", "url": url},
        }))
    return salida


# --- Cambios posteriores --------------------------------------------------------------------------


def _anotar(ficha: dict[str, Any], cambio: dict[str, Any]) -> None:
    """Aviso y enlace de un cambio. Una ampliación mueve el cierre; si toca las plazas, dejan de darse."""
    referencia, url = _referencia(cambio)
    parrafos = _parrafos(cambio["bloques"])
    nota = f"El BOJA publicó un cambio el {_dia_es(cambio['publicado'])} ({referencia}): compruébalo."
    amplia = next((m for p in parrafos if (m := _AMPLIA.search(p))), None)
    nuevo = plazo(parrafos, cambio["publicado"])[0] if any("nuevo plazo" in norm(p) for p in parrafos) else []
    fechas = next((f for p in parrafos if (f := fechas_del_plazo(p, cambio["publicado"]))), None)
    if amplia and fechas and ficha["plazos"]:
        # «Ampliar en un día hábil el plazo… finalizará el día 9 de diciembre»: la fecha ya cuenta los
        # festivos de Andalucía, que la estimación no conoce.
        ficha["plazos"][0] |= {"plazo_id": "boja-plazo", "fin": fechas[1].isoformat(), "mas_informacion": fechas[2][:500]}
        nota += " Amplía el plazo."
    elif amplia and (dias := _cuantos(amplia["n"])) and ficha["plazos"]:
        fin = date.fromisoformat(ficha["plazos"][0]["fin"])
        ficha["plazos"][0]["fin"] = cierre_estimado(fin, dias, "hábiles" if "bil" in amplia["tipo"] else "naturales").isoformat()
        nota += " Amplía el plazo."
    elif nuevo:
        ficha["plazos"] = [dict(p) for p in nuevo]
        ficha["raw"]["plazo_reabierto"] = True
        nota += " Abre un plazo nuevo."
    if any(re.search(r"\b\d+ plazas\b|n[uú]mero de plazas|total plazas", p, re.IGNORECASE) for p in parrafos) or any(
        not isinstance(b, str) for b in cambio["bloques"]
    ):
        ficha["plazas"] = dict.fromkeys(ficha["plazas"])
        nota += " Puede cambiar el número de plazas."
    ficha["observaciones"] = f"{ficha['observaciones']} {nota}".strip()
    ficha["disposiciones"].append({
        "id": referencia, "descripcion": cambio["titulo"], "fuente": "BOJA", "fecha_disposicion": None,
        "fecha_publicacion": cambio["publicado"].isoformat(), "mas_informacion": url,
    })
    ficha["search_text"] = search_text(ficha)


def _objeto(acto: dict[str, Any]) -> str:
    """Lo que convoca, sin las fechas ni el número del boletín."""
    return re.sub(r"\s*\(boja.*", "", re.split(r"por (?:la|el) que ", norm(acto["titulo"]))[-1])


def _solo_comision(cambio: dict[str, Any]) -> bool:
    """Cambia quién corrige, no la convocatoria."""
    return bool(re.search(r"composici[oó]n de la comisi[oó]n", " ".join(_parrafos(cambio["bloques"])), re.IGNORECASE))


def construir(actos: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[str]]:
    """Fichas y análisis de los anuncios leídos (con su texto), con sus cambios posteriores."""
    analisis: dict[str, dict[str, Any]] = {}
    avisos: list[str] = []
    suyas: dict[str, list[dict[str, Any]]] = {}
    actos = sorted(actos, key=lambda a: (a["publicado"], a["id"]))
    convocan = [a for a in actos if es_convocatoria(a["titulo"])]
    for acto in convocan:
        try:
            leidas = fichas_de(acto)
            suyas[acto["id"]] = [f for f, _ in leidas]
            analisis |= {f["referencia"]: a for f, a in leidas}
        except Exception as error:  # noqa: BLE001 - un anuncio raro no debe tumbar el resto
            avisos.append(f"BOJA: no se pudo leer {acto['id']} ({type(error).__name__})")
    for cambio in (a for a in actos if es_cambio(a["titulo"])):
        if _solo_comision(cambio):
            continue
        citadas = _citadas(cambio["titulo"])
        candidatas = [
            o for o in convocan
            if o["dispuesto"] in citadas and o["publicado"] <= cambio["publicado"] and _mismo(cambio["titulo"], o["titulo"])
        ]
        # Un organismo puede firmar varias el mismo día: vale la que se llama igual.
        if len(candidatas) > 1:
            candidatas = [max(candidatas, key=lambda o: SequenceMatcher(None, _objeto(cambio), _objeto(o)).ratio())]
        for original in candidatas:
            if re.search(r"se deja sin efecto (?:la|el) (?:resoluci|acuerdo|orden|convocatoria)", cambio["titulo"], re.IGNORECASE):
                suyas[original["id"]] = []
            for ficha in suyas.get(original["id"], []):
                _anotar(ficha, cambio)
    fichas = [f for grupo in suyas.values() for f in grupo]
    return fichas, {f["referencia"]: analisis[f["referencia"]] for f in fichas}, avisos


def sincronizar(
    fetcher: Fetcher, desde: date, hasta: date,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], list[str]]:
    """Fichas, análisis por referencia y avisos. Un fallo del BOJA nunca impide publicar el BOE."""
    avisos: list[str] = []
    dias: list[date] = []
    for anio in range(desde.year, hasta.year + 1):
        try:
            dias += fetcher.get(
                config.BOJA_CALENDARIO.format(anio=anio), source="boja", ttl=config.TTL_BOE_SUMARIO, timeout=40,
                validate=parse_calendario,
            ).parsed
        except OposicionesError as error:
            avisos.append(f"BOJA: no se pudo leer el calendario de {anio} ({error})")
    actos = []
    for dia in (d for d in dias if desde <= d <= hasta):
        try:
            titulos = titulos_del_dia(fetcher, dia, hasta)
        except OposicionesError as error:
            avisos.append(f"BOJA: no se pudo leer el {_dia_es(dia)} ({error})")
            continue
        for acto in titulos:
            if not _es_de_la_junta(acto) or not (es_convocatoria(acto["titulo"]) or es_cambio(acto["titulo"])):
                continue
            try:
                actos.append(acto | fetcher.get(
                    config.BOJA_TEXTO.format(id=acto["id"]), source="boja", ttl=config.TTL_BOE_DOC, timeout=40,
                    validate=parse_texto,
                ).parsed)
            except OposicionesError as error:
                avisos.append(f"BOJA: no se pudo leer {acto['id']} ({error})")
    fichas, analisis, otros = construir(actos)
    return fichas, analisis, avisos + otros
