"""Grupo de una plaza cuando el anuncio del BOE no lo dice, pero lo fija una norma.

Solo reglas con respaldo: la ley autonómica (Policía Local y bomberos), la ley de régimen local
(subescalas y títulos) y la tasa de examen del Estado, que depende del grupo. Si ninguna se aplica
(oficios, cometidos especiales, delineantes…), el grupo no se sabe: está en las bases.
"""

from __future__ import annotations

import re
from typing import Any

from ..normalize import norm

# Policía Local: categoría -> grupo, según la ley de coordinación de cada comunidad (textos
# consolidados del BOE, leídos el 21/12/2026). Las anteriores al EBEP hablan de grupos A, B, C:
# equivalen a A1, A2 y C1 (EBEP, disp. trans. 3.ª). "base" es agente o policía.
# Sin Navarra (tiene sus propios niveles), Ceuta ni Melilla (no tienen ley).
_AMBOS_A2 = {"inspector": "A2", "subinspector": "A2", "oficial": "C1", "base": "C1"}
_POLICIA: dict[str, tuple[str, dict[str, str]]] = {
    "ANDALUCÍA": (
        "Ley 6/2023 de Andalucía, art. 23", {"intendente": "A1", **_AMBOS_A2},
    ),
    "ARAGÓN": (
        "Ley 8/2013 de Aragón, art. 22",
        {"superintendente": "A1", "intendente": "A1", **_AMBOS_A2},
    ),
    "ASTURIAS, PRINCIPADO DE": (
        "Ley 2/2007 de Asturias",
        {"comisario": "A1", "intendente": "A2", "inspector": "A2", "subinspector": "C1",
         "base": "C1"},
    ),
    "BALEARS, ILLES": (
        "Ley 4/2013 de Illes Balears", {"intendente": "A1", "comisario": "A1", **_AMBOS_A2},
    ),
    "CANARIAS": (
        "Ley 6/1997 de Canarias", {"comisario": "A1", "subcomisario": "A1", **_AMBOS_A2},
    ),
    "CANTABRIA": (
        "Ley 5/2000 de Cantabria",
        {"comisario": "A1", "subcomisario": "A1", "intendente": "A2", "inspector": "A2",
         "subinspector": "B", "oficial": "C1", "base": "C1"},
    ),
    "CASTILLA Y LEÓN": (
        "Ley 9/2003 de Castilla y León",
        {"superintendente": "A1", "intendente": "A1", **_AMBOS_A2},
    ),
    "CASTILLA-LA MANCHA": (
        "Ley 8/2002 de Castilla-La Mancha, art. 14",
        {"superintendente": "A1", "intendente": "A1", **_AMBOS_A2},
    ),
    "CATALUÑA": (
        "Ley 16/1991 de Cataluña, art. 24",
        {"superintendente": "A1", "intendente": "A1", "inspector": "A2", "subinspector": "C1",
         "sargento": "C1", "cabo": "C1", "base": "C1"},
    ),
    "COMUNITAT VALENCIANA": (
        "Ley 17/2017 de la Comunitat Valenciana",
        {"comisario": "A1", "intendente": "A2", "inspector": "A2", "oficial": "B", "base": "C1"},
    ),
    "EXTREMADURA": (
        "Ley 7/2017 de Extremadura, art. 29",
        {"superintendente": "A1", "intendente": "A1", **_AMBOS_A2},
    ),
    "GALICIA": (
        "Ley 4/2007 de Galicia",
        {"superintendente": "A1", "intendente": "A1", "inspector": "A2", "oficial": "C1",
         "base": "C1"},
    ),
    "MADRID, COMUNIDAD DE": (
        "Ley 1/2018 de Madrid, art. 33", {"comisario": "A1", **_AMBOS_A2},
    ),
    "MURCIA, REGIÓN DE": (
        "Ley 6/2019 de Murcia",
        {"comisario": "A1", "inspector": "A2", "subinspector": "B", "base": "C1"},
    ),
    "PAÍS VASCO": (
        "Decreto Legislativo 1/2020 del País Vasco, art. 35",
        {"intendente": "A1", "comisario": "A2", "subcomisario": "A2", "oficial": "C1",
         "suboficial": "C1", "base": "C1"},
    ),
    "RIOJA, LA": (
        "Ley 5/2010 de La Rioja",
        {"comisario": "A1", "inspector": "A1", "subinspector": "A2", "oficial": "C1",
         "base": "C1"},
    ),
}
# Bomberos: solo las comunidades cuya ley fija el grupo de cada categoría.
_BOMBEROS: dict[str, tuple[str, dict[str, str]]] = {
    "ARAGÓN": (
        "Ley 1/2013 de Aragón",
        {"inspector": "A1", "subinspector": "A2", "oficial": "C1", "bombero": "C1"},
    ),
    "ANDALUCÍA": (
        "Ley 2/2002 de Andalucía, art. 39",
        {"intendente": "A1", "oficial": "A2", "inspector": "B", "subinspector": "B",
         "bombero": "C1"},
    ),
    "CASTILLA Y LEÓN": (
        "Ley 4/2007 de Castilla y León",
        {"oficial tecnico": "A1", "oficial superior": "A1", "suboficial": "A2", "sargento": "A2",
         "cabo": "C1", "bombero": "C1"},
    ),
    "COMUNITAT VALENCIANA": (
        "Ley 7/2011 de la Comunitat Valenciana",
        {"inspector": "A1", "oficial": "A2", "suboficial": "B", "sargento": "B", "cabo": "B",
         "bombero": "C1"},
    ),
    "PAÍS VASCO": (
        "Ley 12/2023 del País Vasco",
        {"inspector": "A1", "oficial": "A2", "suboficial": "B", "sargento": "C1", "cabo": "C1",
         "bombero": "C1"},
    ),
}
_RAICES = (
    ("superintendent", "superintendente"), ("intendent", "intendente"),
    ("subcomisari", "subcomisario"), ("comisari", "comisario"),
    ("subinspector", "subinspector"), ("inspector", "inspector"),
    ("suboficial", "suboficial"), ("oficial", "oficial"), ("sargent", "sargento"),
    ("cabo", "cabo"), ("caporal", "cabo"), ("bomber", "bombero"),
    ("agent", "base"), ("policia", "base"), ("guardia", "base"),
)
_ES_POLICIA = re.compile(r"\b(?:policias? (?:local|municipal)|guardia urbana)")
_ES_BOMBERO = re.compile(r"\b(?:bomber[oa]s?|extincion de incendios)\b")


def _categoria(puesto: str) -> str | None:
    # "Jefe/a de Grupo - Suboficial - del Servicio de Extinción de Incendios" (Valladolid).
    puesto = re.sub(r"^jef[ea] (?:a )?de grupo (?=suboficial\b)", "", puesto)
    primera = puesto.split(" ", 1)[0]
    return next((nombre for raiz, nombre in _RAICES if primera.startswith(raiz)), None)


POLICIA_LOCAL = "Policía Local"
BOMBEROS = "Bomberos y extinción de incendios"


def servicio(puesto: str, clase: str | None = None) -> str | None:
    """Cuerpo de una plaza: hay anuncios que solo dicen "Cabo" y el resto lo da la clase."""
    puesto, clase = norm(puesto), norm(clase)
    if _ES_BOMBERO.search(puesto):  # también "Jefe de Grupo del Servicio de Extinción de Incendios"
        return BOMBEROS
    categoria = _categoria(puesto)
    if not categoria:
        return None
    if "extincion de incendios" in clase:
        return BOMBEROS
    if _ES_POLICIA.search(puesto) or (categoria != "base" and "policia local" in clase):
        return POLICIA_LOCAL
    return None


def por_ley(puesto: str, comunidad: str | None, clase: str | None = None) -> tuple[str, str] | None:
    """(grupo, norma) de una plaza de Policía Local o de bomberos.

    ``clase`` es la del anuncio ("Policía Local y sus auxiliares"): sirve para "Subinspector" a
    secas, pero no para un "Agente cívico" o un auxiliar, que no son del cuerpo."""
    cuerpo = servicio(puesto, clase)
    puesto = norm(puesto)
    categoria = _categoria(puesto)
    if not cuerpo or not categoria or not comunidad:
        return None
    if cuerpo == BOMBEROS:
        norma, tabla = _BOMBEROS.get(comunidad, ("", {}))
        dos_palabras = " ".join(re.sub(r"\b[ao]\b ?", "", puesto).split()[:2])
        grupo = tabla.get(dos_palabras) or tabla.get(categoria)
    else:
        norma, tabla = _POLICIA.get(comunidad, ("", {}))
        grupo = tabla.get(categoria)
    return (grupo, norma) if grupo else None


# Subescala Técnica de Administración Especial sin clase: la clase la da el título que las leyes
# exigen para ejercer esa profesión (RDLeg. 781/1986, art. 171.1): superior, A1; medio, A2. Solo
# profesiones sin duda; "Ingeniero/a" a secas puede ser de cualquiera de los dos.
_TITULO_MEDIO = re.compile(
    r"(?:ingenier[oa]s? (?:[ao] )?tecnic[oa]|arquitect[oa]s? (?:[ao] )?tecnic[oa]|"
    r"trabajador(?:es|a)? (?:a )?social|enfermer[oa]|tecnic[oa]s? (?:[ao] )?medi[oa]\b)"
)
_TITULO_SUPERIOR = re.compile(
    r"(?:medic[oa]|veterinari[oa]|farmaceutic[oa]|psicolog[oa]|"
    r"arquitect[oa]s?\b(?! (?:[ao] )?tecnic)|"
    r"ingenier[oa]s? (?:[ao] )?(?:industrial|de caminos|de montes|de minas|agronom[oa]|"
    r"de telecomunicacion(?:es)?|aeronautic[oa]|naval)\b)"
)


def por_titulo(puesto: str) -> str | None:
    puesto = norm(puesto)
    if _TITULO_MEDIO.match(puesto):
        return "A2"
    return "A1" if _TITULO_SUPERIOR.match(puesto) else None


def por_nombre(puesto: str, subescala: str, clase: str) -> str | None:
    """Anuncios que mezclan subescala y clase ("subescala Administrativa y clase Auxiliar").

    Se da el grupo si el nombre del puesto es el de una subescala de Administración General
    (RDLeg. 781/1986, art. 169) y coincide con la subescala o con la clase que dice el anuncio."""
    puesto = norm(puesto)
    dichas = {*subescala.split(), *clase.split()}
    if puesto.startswith("auxiliar administrativ"):
        return "C2" if "auxiliar" in dichas else None
    if puesto.startswith("administrativ"):
        return "C1" if "administrativa" in dichas and "auxiliar" not in dichas else None
    if re.match(r"tecnic[oa]s? (?:[ao] )?de administracion general", puesto):
        # "Subescala Técnica (A1) y clase Media (A2)": el anuncio se contradice y no se elige.
        return "A1" if dichas & {"tecnica", "superior"} and "media" not in dichas else None
    if re.match(r"tecnic[oa]s? (?:[ao] )?medi[oa]\b", puesto):
        return "A2" if "media" in dichas else None
    return None


_HABILITACION = re.compile(r"\bhabilitacion de caracter nacional\b")
_INFORMATICA_SUPERIOR = re.compile(r"tecnic[oa]s? (?:[ao] )?titulad[oa]s? superior(?:es)? en informatica")


def por_norma(puesto: str, texto: str) -> tuple[str, str] | None:
    """(grupo, norma) de escalas y categorías que una norma estatal clasifica por su nombre."""
    puesto = norm(puesto)
    if puesto.startswith("escala") and _HABILITACION.search(puesto):
        return "A1", "Real Decreto 128/2018, art. 18"
    if _INFORMATICA_SUPERIOR.match(puesto) and "personal estatutario" in norm(texto):
        return "A1", "Real Decreto 184/2015, anexo (categorías del personal estatutario)"
    return None


# Tasa de examen del Estado (Ley 66/1997, art. 18): su importe depende del grupo. Tarifas de 2026,
# comprobadas con las 18 convocatorias que además dicen el grupo. En promoción interna se paga la
# mitad. Si cambian, no se reconocerá ninguna y el grupo quedará vacío.
_TASA = {"31,10": "A1", "23,33": "A2", "15,57": "C1", "11,66": "C2", "9,32": "SIN"}
_TASA_INTERNA = {"15,55": "A1", "11,67": "A2", "7,79": "C1", "5,83": "C2", "4,66": "SIN"}
# "se deberá abonar 31,10 euros en el turno general": el párrafo va bajo el título "Pago de las tasas".
_FRASE_TASA = re.compile(
    r"[^\n]*(?:\btasa\b[^\n]*|\bdeber[aá] abonar )\d+,\d\d euros[^\n]*", re.IGNORECASE
)
_GRUPO_TASA = re.compile(r"\b(?:sub)?grupo (A1|A2|B|C1|C2|E)\b")


def por_tasa(texto: str, interna: bool = False) -> list[str]:
    frases = " ".join(_FRASE_TASA.findall(texto))
    dichos = ["SIN" if g == "E" else g for g in _GRUPO_TASA.findall(frases)]
    if dichos:
        return list(dict.fromkeys(dichos))
    importes = re.findall(r"\b(\d+,\d\d) euros", frases)
    if interna and importes and not any(i in _TASA for i in importes):
        # La reducida de un grupo se parece a la normal de otro: solo vale la más alta.
        alta = max(importes, key=lambda i: float(i.replace(",", ".")))
        return [_TASA_INTERNA[alta]] if alta in _TASA_INTERNA else []
    return list(dict.fromkeys(_TASA[i] for i in importes if i in _TASA))


_TASA_PROMOCION = re.compile(r"\b(\d+,\d\d) euros para el sistema (?:general )?de promoción interna")


def tasas_por_grupo(texto: str) -> list[dict[str, Any]]:
    """Tasa de cada grupo en una convocatoria del Estado con plazas de varios; vacío si es una sola.

    ``libre`` e ``interna`` son ``None`` si el anuncio no da ese importe."""
    frases = " ".join(_FRASE_TASA.findall(texto))
    importes = re.findall(r"\b(\d+,\d\d) euros", frases, re.IGNORECASE)
    libres = {_TASA[i]: i for i in importes if i in _TASA}
    # La interna de un grupo coincide con la reducida (familia numerosa) de la libre: con importes
    # de turno libre, solo cuenta si la frase dice que es la de promoción interna.
    de_interna = _TASA_PROMOCION.findall(frases) if libres else importes
    internas = {_TASA_INTERNA[i]: i for i in de_interna if i in _TASA_INTERNA}
    codigos = [g for g in ("SIN", "C2", "C1", "A2", "A1") if g in libres or g in internas]
    if len(codigos) < 2:
        return []

    def euros(importe: str | None) -> float | None:
        return float(importe.replace(",", ".")) if importe else None

    return [
        {"grupo": g, "libre": euros(libres.get(g)), "interna": euros(internas.get(g))}
        for g in codigos
    ]
