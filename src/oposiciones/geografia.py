"""Provincias y comunidades con los nombres que usa el PAG, para que las convocatorias que
vienen del BOE se filtren igual que las del PAG (`--provincia`, `--comunidad`)."""

from __future__ import annotations

from .normalize import norm

AND, ARA, AST, BAL, CAN, CANT = (
    "ANDALUCÍA", "ARAGÓN", "ASTURIAS, PRINCIPADO DE", "BALEARS, ILLES", "CANARIAS", "CANTABRIA",
)
CYL, CLM, CAT, VAL, EXT, GAL = (
    "CASTILLA Y LEÓN", "CASTILLA-LA MANCHA", "CATALUÑA", "COMUNITAT VALENCIANA", "EXTREMADURA",
    "GALICIA",
)
MAD, MUR, NAV, PV, RIO = (
    "MADRID, COMUNIDAD DE", "MURCIA, REGIÓN DE", "NAVARRA, COMUNIDAD FORAL DE", "PAÍS VASCO",
    "RIOJA, LA",
)

# Provincia (como la escribe el PAG) -> comunidad.
PROVINCIAS: dict[str, str] = {
    "ALMERÍA": AND, "CÁDIZ": AND, "CÓRDOBA": AND, "GRANADA": AND, "HUELVA": AND, "JAÉN": AND,
    "MÁLAGA": AND, "SEVILLA": AND,
    "HUESCA": ARA, "TERUEL": ARA, "ZARAGOZA": ARA,
    "ASTURIAS": AST, "BALEARS (ILLES)": BAL, "LAS PALMAS": CAN, "SANTA CRUZ DE TENERIFE": CAN,
    "CANTABRIA": CANT,
    "ÁVILA": CYL, "BURGOS": CYL, "LEÓN": CYL, "PALENCIA": CYL, "SALAMANCA": CYL, "SEGOVIA": CYL,
    "SORIA": CYL, "VALLADOLID": CYL, "ZAMORA": CYL,
    "ALBACETE": CLM, "CIUDAD REAL": CLM, "CUENCA": CLM, "GUADALAJARA": CLM, "TOLEDO": CLM,
    "BARCELONA": CAT, "GIRONA": CAT, "LLEIDA": CAT, "TARRAGONA": CAT,
    "ALICANTE": VAL, "CASTELLÓN": VAL, "VALENCIA": VAL,
    "BADAJOZ": EXT, "CÁCERES": EXT,
    "A CORUÑA": GAL, "LUGO": GAL, "OURENSE": GAL, "PONTEVEDRA": GAL,
    "MADRID": MAD, "MURCIA": MUR, "NAVARRA": NAV,
    "ARABA/ÁLAVA": PV, "BIZKAIA": PV, "GIPUZKOA": PV,
    "LA RIOJA": RIO, "CEUTA": "CIUDAD DE CEUTA", "MELILLA": "CIUDAD DE MELILLA",
}

# Variantes que aparecen en los títulos del BOE: "(Alicante/Alacant)", "(Illes Balears)"...
_VARIANTES = {
    "alacant": "ALICANTE", "castello": "CASTELLÓN", "valencia": "VALENCIA",
    "illes balears": "BALEARS (ILLES)", "baleares": "BALEARS (ILLES)", "balears": "BALEARS (ILLES)",
    "alava": "ARABA/ÁLAVA", "araba": "ARABA/ÁLAVA", "vizcaya": "BIZKAIA", "guipuzcoa": "GIPUZKOA",
    "la coruna": "A CORUÑA", "coruna": "A CORUÑA", "orense": "OURENSE", "gerona": "GIRONA",
    "lerida": "LLEIDA", "rioja": "LA RIOJA", "principado de asturias": "ASTURIAS",
    "comunidad de madrid": "MADRID", "region de murcia": "MURCIA",
    "comunidad foral de navarra": "NAVARRA", "nafarroa": "NAVARRA", "tenerife": "SANTA CRUZ DE TENERIFE",
    # Capitales e islas que aparecen en el nombre del organismo y no son la provincia.
    "las palmas de gran canaria": "LAS PALMAS", "gran canaria": "LAS PALMAS",
    "fuerteventura": "LAS PALMAS", "lanzarote": "LAS PALMAS", "la palma": "SANTA CRUZ DE TENERIFE",
    "santa cruz de tenerife": "SANTA CRUZ DE TENERIFE", "mallorca": "BALEARS (ILLES)",
    "menorca": "BALEARS (ILLES)", "eivissa": "BALEARS (ILLES)", "ibiza": "BALEARS (ILLES)",
    "formentera": "BALEARS (ILLES)", "palma de mallorca": "BALEARS (ILLES)",
    "vitoria gasteiz": "ARABA/ÁLAVA", "vitoria": "ARABA/ÁLAVA", "bilbao": "BIZKAIA",
    "donostia": "GIPUZKOA", "san sebastian": "GIPUZKOA", "pamplona": "NAVARRA",
    "iruna": "NAVARRA", "logrono": "LA RIOJA", "santander": "CANTABRIA", "oviedo": "ASTURIAS",
    "merida": "BADAJOZ", "santiago de compostela": "A CORUÑA", "cartagena": "MURCIA",
    "elche": "ALICANTE", "elx": "ALICANTE", "jerez de la frontera": "CÁDIZ",
    "algeciras": "CÁDIZ", "marbella": "MÁLAGA",
}
_POR_CLAVE = {norm(p): p for p in PROVINCIAS} | {norm(k): v for k, v in _VARIANTES.items()}

# "COMUNIDAD AUTÓNOMA DE ARAGÓN" (departamento del BOE) -> comunidad del PAG.
_COMUNIDADES = {norm(c.split(",")[0]): c for c in set(PROVINCIAS.values())} | {
    "principado de asturias": AST, "illes balears": BAL, "comunidad de madrid": MAD,
    "region de murcia": MUR, "comunidad foral de navarra": NAV, "la rioja": RIO,
    "pais vasco": PV, "cataluna": CAT, "comunitat valenciana": VAL,
    "las illes balears": BAL, "la region de murcia": MUR,
}


def provincia(texto: str | None) -> str | None:
    """"Alicante/Alacant", "Valencia/València", "Illes Balears" -> provincia del PAG."""
    if not texto:
        return None
    for parte in [texto, *texto.split("/")]:
        clave = norm(parte)
        if clave in _POR_CLAVE:
            return _POR_CLAVE[clave]
    return None


def comunidad_de(provincia_pag: str | None) -> str | None:
    return PROVINCIAS.get(provincia_pag or "")


def comunidad_de_departamento(departamento: str | None) -> str | None:
    """"COMUNIDAD AUTÓNOMA DE ARAGÓN", "COMUNITAT VALENCIANA" -> comunidad del PAG."""
    clave = norm(departamento)
    for prefijo in ("comunidad autonoma de ", "comunidad autonoma del ", "comunidad autonoma "):
        if clave.startswith(prefijo):
            clave = clave[len(prefijo):]
    return _COMUNIDADES.get(clave)


# Universidades públicas cuyo nombre no es el de una provincia ni el de su comunidad.
_UNIVERSIDADES = {
    "la laguna": CAN, "jaume i": VAL, "miguel hernandez": VAL, "rey juan carlos": MAD,
    "alcala": MAD, "pablo de olavide": AND, "pompeu fabra": CAT, "rovira i virgili": CAT,
    "politecnica de catalunya": CAT, "vigo": GAL, "santiago de compostela": GAL,
    "castilla la mancha": CLM, "extremadura": EXT, "publica de navarra": NAV,
    "del pais vasco": PV, "illes balears": BAL,
}


def comunidad_de_universidad(organismo: str | None) -> str | None:
    """"Universidad de La Laguna" -> CANARIAS. ``None`` si no es una de las conocidas."""
    clave = norm(organismo)
    if not clave.startswith("universi"):
        return None
    return next((c for nombre, c in _UNIVERSIDADES.items() if f" {nombre}" in clave), None)


# Consorcios del Estado con sede en una ciudad que no da nombre a su provincia.
_CONSORCIOS = {"zona franca de vigo": "PONTEVEDRA"}


def provincia_de_consorcio(organismo: str | None) -> str | None:
    clave = norm(organismo)
    if not clave.startswith("consorcio"):
        return None
    return next((p for nombre, p in _CONSORCIOS.items() if clave.endswith(nombre)), None)


# Otras formas de pedir una comunidad o una provincia. No están en ``_VARIANTES`` porque ahí se
# reconoce la provincia de un anuncio, y estas no lo son ("Castellón de la Plana" sí es capital).
_OTRAS_COMUNIDADES = {
    "comunidad valenciana": VAL, "pais valenciano": VAL, "pais valencia": VAL,
    "comunitat valenciana": VAL, "catalunya": CAT, "euskadi": PV, "comunidad autonoma vasca": PV,
    "islas baleares": BAL, "illes balears": BAL, "baleares": BAL, "balears": BAL,
    "islas canarias": CAN, "galiza": GAL, "castilla leon": CYL, "castilla la mancha": CLM,
    "comunidad de murcia": MUR, "aragon": ARA,
}
_ISLAS = (
    "mallorca", "menorca", "eivissa", "ibiza", "formentera", "tenerife", "gran canaria",
    "fuerteventura", "lanzarote", "la palma",
)
_SINONIMOS_PROVINCIA = (
    "alacant", "castello", "alava", "araba", "vizcaya", "guipuzcoa", "la coruna", "coruna",
    "orense", "gerona", "lerida", "nafarroa",
)


def lugares() -> dict[str, dict[str, str]]:
    """Nombre normalizado -> filtro de lugar, para buscar en la web y en su MCP.

    Distingue provincia y comunidad: "León" es la provincia, no "Castilla y León"; "Valencia" no
    incluye Alicante. Las ciudades no están (se buscan por el nombre del organismo); las islas dan
    su provincia y se marcan con ``isla``, porque el anuncio no dice la isla.
    """
    salida: dict[str, dict[str, str]] = {}
    for nombre, valor in {**_COMUNIDADES, **_OTRAS_COMUNIDADES}.items():
        salida[norm(nombre)] = {"comunidad": valor}
    for valor in PROVINCIAS:
        for parte in [valor, *valor.split("/")]:
            salida[norm(parte)] = {"provincia": valor}
    for nombre in _SINONIMOS_PROVINCIA:
        salida[norm(nombre)] = {"provincia": _POR_CLAVE[norm(nombre)]}
    for nombre in _ISLAS:
        salida[norm(nombre)] = {"provincia": _POR_CLAVE[norm(nombre)], "isla": nombre.title()}
    # Uniprovinciales: el nombre vale para toda la comunidad, también si el anuncio no da provincia.
    for provincia_, comunidad_ in PROVINCIAS.items():
        if list(PROVINCIAS.values()).count(comunidad_) == 1:
            salida[norm(provincia_)] = {"comunidad": comunidad_}
    return dict(sorted(salida.items()))
