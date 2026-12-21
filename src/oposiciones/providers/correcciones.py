"""Correcciones posteriores de una convocatoria publicadas en el BOE.

El XML de un anuncio no cambia su texto cuando se corrige: la corrección es **otro** anuncio, días
después ("…de corrección de errores de la de 12 de noviembre…"). Sin leerlas, una ficha podía
quedarse con el ayuntamiento equivocado o con un plazo que el BOE había vuelto a abrir.

De cada corrección se saca, sin inventar:

- a qué anuncio corrige: el identificador que cita su texto o, si no cita ninguno, el del
  análisis documental del BOE (``anteriores``). Si ambos se contradicen, no se aplica nada y
  solo se avisa;
- los cambios literales "donde dice «…», debe decir «…»", que se aplican únicamente si el texto
  aparece una sola vez;
- si deja sin efecto la convocatoria;
- el párrafo que abre un nuevo plazo de solicitudes.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from ..normalize import clean_text, iso_date

_CORRIGE = re.compile(
    r"correcci[oó]n(?:es)? de err|corrig|rectifica|modifica|deja\w*(?: parcialmente)? sin efecto|"
    r"ampl[ií]a\w* (?:el|los) plazo",
    re.IGNORECASE,
)
_DE_CONVOCATORIA = re.compile(r"convoca|selectiv|para proveer", re.IGNORECASE)
# Correcciones de otras cosas: listas de admitidos o aprobados, tribunales, provisión de puestos
# entre funcionarios.
_DE_OTRA_COSA = re.compile(
    r"relaci[oó]n(?:es)? |admitidas|aprobad|composici[oó]n|tribunal|[oó]rgano de selecci|"
    r"comisi[oó]n de (?:selecci|valoraci|servicios)|vocales|nombra|puestos? de trabajo|"
    r"provisi[oó]n de puestos|libre designaci|traslado|concurso (?:espec|general|unitario)|"
    r"cuerpos docentes universitarios",
    re.IGNORECASE,
)
_SIN_EFECTO = re.compile(r"deja\w* sin efecto", re.IGNORECASE)
_ID = re.compile(r"BOE-A-\d{4}-\d+")
_NUEVO_PLAZO = re.compile(
    r"(?:nuevo|ampl[ií]a\w*(?: el)?|(?:re)?abre\w*(?: el| un)?) plazo (?:de|para la) presentaci",
    re.IGNORECASE,
)
_AMPLIA = re.compile(r"ampl[ií]a el plazo", re.IGNORECASE)
_DONDE_DICE = re.compile(
    r"donde dice:?\s*«(.+?)»[.,;]*\s*debe decir:?\s*«(.+)»\s*\.?\s*$", re.IGNORECASE | re.DOTALL
)


def es_correccion(item: dict[str, Any]) -> bool:
    """Por el título: corrige, modifica o anula una convocatoria (no una lista ni un tribunal)."""
    titulo = item.get("titulo") or ""
    return bool(
        _CORRIGE.search(titulo)
        and _DE_CONVOCATORIA.search(titulo)
        and not _DE_OTRA_COSA.search(titulo)
    )


def _limpia_cita(texto: str) -> str:
    """Quita las comillas interiores y el punto final: «“Resolución…, una plaza”»."""
    return clean_text(texto).strip("“”\"' ").rstrip(".").strip("“”\"' ")


def _sustituciones(texto: str) -> list[list[str]]:
    cambios = []
    for parrafo in texto.split("\n\n"):
        match = _DONDE_DICE.search(parrafo)
        if match:
            dice, debe = _limpia_cita(match.group(1)), _limpia_cita(match.group(2))
            if dice and debe and dice != debe:
                cambios.append([dice, debe])
    return cambios


def interpretar(documento: dict[str, Any], publicado: date | None = None) -> dict[str, Any]:
    """Qué corrige un anuncio. ``originales`` vacío: no se sabe a cuál se refiere."""
    texto = documento.get("texto") or ""
    propio = documento.get("boe_id")
    citados = [i for i in dict.fromkeys(_ID.findall(texto)) if i != propio]
    anteriores = documento.get("anteriores") or []
    del_analisis = [a["boe_id"] for a in anteriores if a.get("boe_id")]
    originales = citados or del_analisis
    dudosa = bool(citados and del_analisis and not set(citados) & set(del_analisis))
    if dudosa:  # el BOE se contradice: se avisa en los dos, no se cambia ninguno
        originales = list(dict.fromkeys([*citados, *del_analisis]))
    nuevo_plazo = next(
        (p for p in texto.split("\n\n") if _NUEVO_PLAZO.search(p) and "donde dice" not in p.lower()),
        None,
    )
    return {
        "boe_id": propio,
        "fecha": publicado.isoformat() if publicado else iso_date(documento.get("fecha_publicacion")),
        "url": documento.get("url_html"),
        "titulo": documento.get("titulo") or "",
        "originales": originales,
        "dudosa": dudosa,
        "sin_efecto": bool(_SIN_EFECTO.search(documento.get("titulo") or "")) and not nuevo_plazo,
        "sustituciones": _sustituciones(texto),
        "nuevo_plazo": nuevo_plazo,
        "amplia": bool(nuevo_plazo)
        or any(_AMPLIA.search(a.get("texto") or "") for a in anteriores),
    }


def cambios(correccion: dict[str, Any], maximo: int = 3) -> list[tuple[str, str]]:
    """Qué cambia cada "donde dice / debe decir", sin repetir la frase entera: solo las palabras
    distintas, con las dos anteriores para que se entienda ("del Ayuntamiento de Armilla")."""
    salida: list[tuple[str, str]] = []
    for dice, debe in correccion["sustituciones"]:
        antes, ahora = dice.split(), debe.split()
        i = 0
        while i < min(len(antes), len(ahora)) and antes[i] == ahora[i]:
            i += 1
        j = 0
        while j < min(len(antes), len(ahora)) - i and antes[-1 - j] == ahora[-1 - j]:
            j += 1
        i = max(i - 2, 0)
        par = tuple(
            " ".join(p[i : len(p) - j]).strip(" ,.;")[:160] for p in (antes, ahora)
        )
        if par[0] != par[1] and not any(par[0] in a and par[1] in b for a, b in salida):
            salida.append((par[0], par[1]))
    return salida[:maximo]


def anulada(correcciones: list[dict[str, Any]]) -> bool:
    """El BOE dejó sin efecto la convocatoria (y no hay duda de a cuál se refiere)."""
    return any(c["sin_efecto"] and not c["dudosa"] for c in correcciones)


def _reemplaza(texto: str, dice: str, debe: str) -> tuple[str, bool]:
    # Límites de palabra: «concurso» no debe cambiar «concurso-oposición».
    patron = re.compile(rf"(?<![\w-]){re.escape(dice)}(?![\w-])")
    if len(patron.findall(texto)) != 1:
        return texto, False
    return patron.sub(lambda _: debe, texto), True


def corregir(texto: str, correcciones: list[dict[str, Any]]) -> str:
    """Aplica los "donde dice / debe decir" que aparecen una sola vez en el texto."""
    for correccion in correcciones:
        if correccion["dudosa"]:
            continue
        for dice, debe in correccion["sustituciones"]:
            texto, _ = _reemplaza(texto, dice, debe)
    return texto
