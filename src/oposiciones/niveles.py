"""Filtros personales orientativos: nivel de titulación del usuario y turno de las plazas.

``--mi-nivel`` compara el **nivel** de titulación, no el título concreto: un Grado en Derecho
encaja por nivel en una plaza A1 de Enfermería, aunque no permita presentarse. Por eso el
filtro siempre va acompañado de un aviso.

Reglas (EBEP, art. 76 y disp. trans. 3.ª): un título superior permite los grupos inferiores.
El PAG no distingue el grupo B, que queda dentro de C1 (ver ``db.GRUPO_EQUIVALENTE``); los
anuncios del BOE sí pueden decirlo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .errors import UsageError
from .normalize import norm, strip_accents

AVISO_NIVEL = (
    "--mi-nivel es orientativo: compara el nivel de titulación, no el título concreto "
    "(un grado no sirve para cualquier plaza A1) ni otros requisitos; revisa las bases"
)


@dataclass(frozen=True)
class Nivel:
    nombre: str
    grupos: tuple[str, ...]
    doctorado: bool = False


_UNIVERSITARIO = ("A1", "A2", "B", "C1", "C2", "SIN")

NIVELES: dict[str, Nivel] = {
    "doctorado": Nivel("doctorado", _UNIVERSITARIO, doctorado=True),
    "master": Nivel("master", _UNIVERSITARIO),
    "grado": Nivel("grado", _UNIVERSITARIO),
    "licenciatura": Nivel("licenciatura", _UNIVERSITARIO),
    "diplomatura": Nivel("diplomatura", ("A2", "B", "C1", "C2", "SIN")),
    "tecnico-superior": Nivel("tecnico-superior", ("B", "C1", "C2", "SIN")),
    "bachillerato": Nivel("bachillerato", ("C1", "C2", "SIN")),
    "tecnico": Nivel("tecnico", ("C1", "C2", "SIN")),
    "eso": Nivel("eso", ("C2", "SIN")),
    "sin-titulacion": Nivel("sin-titulacion", ("SIN",)),
}

_ALIAS_NIVEL = {
    "doctor": "doctorado",
    "doctora": "doctorado",
    "master": "master",
    "licenciado": "licenciatura",
    "ingeniero": "licenciatura",
    "arquitecto": "licenciatura",
    "graduado": "grado",
    "universidad": "grado",
    "diplomado": "diplomatura",
    "ingeniero tecnico": "diplomatura",
    "arquitecto tecnico": "diplomatura",
    "fp superior": "tecnico-superior",
    "grado superior": "tecnico-superior",
    "ciclo superior": "tecnico-superior",
    "bachiller": "bachillerato",
    "fp medio": "tecnico",
    "grado medio": "tecnico",
    "ciclo medio": "tecnico",
    "graduado escolar": "eso",
    "secundaria": "eso",
    "sin": "sin-titulacion",
    "ninguna": "sin-titulacion",
    "escolaridad": "sin-titulacion",
    "certificado de escolaridad": "sin-titulacion",
}


def resolver_nivel(value: str | None) -> Nivel | None:
    """Convierte lo que escribe el usuario ("Grado", "FP superior", "máster"...) en un Nivel."""
    if not value:
        return None
    key = norm(value)
    canonical = key.replace(" ", "-") if key.replace(" ", "-") in NIVELES else None
    canonical = canonical or _ALIAS_NIVEL.get(key)
    if canonical is None:
        raise UsageError("nivel de titulación no reconocido; usa uno de: " + ", ".join(NIVELES))
    return NIVELES[canonical]


# Titulación que exige doctorado sin alternativa. "Doctor, Licenciado, Ingeniero, Arquitecto
# o Grado" es una lista de títulos alternativos y no cuenta; "Doctor. Grado en Física" (plaza
# de investigador: doctorado y especialidad) sí.
_DOCTOR_Y_PUNTO = re.compile(
    r"\s*(?:(?:el\s+)?titulo\s+(?:oficial\s+)?de\s+|titulacion\s+academica\s+oficial\s+de\s+)?"
    r"doctor(?:/a|a|ado)?\s*(?:[.;:]|$)"
)
_ALTERNATIVAS = re.compile(
    r"\b(licenciad\w*|licenciatura|grado|graduad\w*|ingenier\w*|arquitect\w*|diplomad\w*|"
    r"diplomatura|master|titulos? universitari\w*)\b"
)
_NO_ES_DOCTORADO = re.compile(r"programa de doctorado|acceder a")
_EXIGE_EXPLICITO = re.compile(
    r"posesion del titulo de doctor|oficial de doctorado|\by doctorado\b|\by doctor\b"
)
_EL_PROPIO_DOCTORADO = re.compile(r"grado de doctor\w*|tesis doctoral")


def exige_doctorado(titulacion: str | None) -> bool:
    text = norm(titulacion)
    if "doctor" not in text or _NO_ES_DOCTORADO.search(text):
        return False
    if _DOCTOR_Y_PUNTO.match(strip_accents(str(titulacion).casefold())):
        return True
    if _EXIGE_EXPLICITO.search(text):
        return True
    return not _ALTERNATIVAS.search(_EL_PROPIO_DOCTORADO.sub(" ", text))


# Lista de títulos universitarios sin carrera concreta: "título de Licenciado, Ingeniero,
# Arquitecto o Grado". Solo se acepta si no queda ninguna otra palabra; ante la duda, no.
_LISTA_DE_TITULOS = re.compile(
    r"\btitulos?\s+(?:universitari\w+\s+)?(?:oficial\w*\s+)?(?:de\s+)?(?P<lista>.+?)"
    r"(?=\s+(?:a la fecha|en la fecha|antes de|de conformidad|segun|o tener cumplidas|"
    r"o cumplir|o en condiciones|o del resguardo|para su expedicion)\b|$)"
)
_PALABRA_GENERICA = re.compile(
    r"licenciad[oa]s?|licenciaturas?|ingenier[oa]s?|ingenierias?|arquitect[oa]s?|arquitecturas?|"
    r"grados?|graduad[oa]s?|diplomad[oa]s?|diplomaturas?|tecnic[oa]s?|superior(?:es)?|"
    r"universitari[oa]s?|titul(?:o|os|acion)|oficial(?:es)?|declarad[oa]s?|equivalentes?|bien|"
    r"a|o|u|y|de|del|el|la|los|las"
)
_TITULO_BASE = re.compile(r"\b(?:licenciad|licenciatura|grado|graduad|diplomad|diplomatura)")
_PIDE_ALGO_MAS = re.compile(r"\b(?:habilit|master|doctor|especialidad|profesion\b)")


def titulacion_generica(titulacion: str | None) -> bool:
    """¿Vale cualquier título universitario de ese nivel? ``False`` si no se puede asegurar."""
    text = norm(titulacion)
    match = _LISTA_DE_TITULOS.search(text)
    if match is None or _PIDE_ALGO_MAS.search(text):
        return False
    lista = match.group("lista")
    return bool(_TITULO_BASE.search(lista)) and all(
        _PALABRA_GENERICA.fullmatch(palabra) for palabra in lista.split()
    )


_ESO = re.compile(r"\b(?:educacion secundaria|graduado escolar|e\.?s\.?o)\b")
_BACHILLER = re.compile(r"\bbachiller(?:ato)?\b")
_FP_SUPERIOR = re.compile(r"\btecnic[oa]s? superior(?:es)?\b|\b(?:profesional|ciclo) de grado superior\b")
_CARRERA_MEDIA = re.compile(r"\b(?:diplomad|diplomatura|(?:ingenier|arquitect)\w+ tecnic)")
_CARRERA = re.compile(r"\b(?:licenciad|licenciatura|grado en|graduad[oa](?: a)? en|titulo universitario)")
_TITULO_EXIGIDO = re.compile(r"\b(?:titulo|titulacion)\b")


def nivel_exigido(titulacion: str | None) -> str | None:
    """Grupo equivalente al título que pide un anuncio sin grupo (personal laboral, sobre todo).

    Es solo el nivel de estudios, no el grupo de la plaza. Con títulos alternativos ("Técnico,
    Graduado en Educación Secundaria") cuenta el más bajo. ``None`` si no queda claro.
    """
    text = norm(titulacion)
    if not _TITULO_EXIGIDO.search(text) or _PIDE_ALGO_MAS.search(text):
        return None
    if _ESO.search(text):
        return "C2"
    if _BACHILLER.search(text):
        return "C1"
    if _FP_SUPERIOR.search(text):
        return "B"
    if _CARRERA_MEDIA.search(text):
        return "A2"
    if _CARRERA.search(text) or titulacion_generica(titulacion):
        return "A1"
    return None


# Grupos que encajan por nivel pero en los que el nivel no basta para saber si el título vale.
# EBEP, art. 76: A1 y A2 piden Grado, u otro título universitario si lo exige la ley; B pide
# Técnico Superior (no dice que valga un título universitario).
POR_CONFIRMAR: dict[str, str] = {
    "A1": "carrera_concreta",
    "A2": "carrera_concreta",
    "B": "tecnico_superior",
}

# Grupos a los que se puede llegar por promoción interna sin el título: a C1 desde C2 con diez
# años de antigüedad, o cinco y un curso (Ley 30/1984, disp. adic. 22.ª).
_INTERNA_SIN_TITULO: dict[str, tuple[str, ...]] = {"eso": ("C1",), "sin-titulacion": ("C1",)}


def para_web() -> dict[str, dict[str, Any]]:
    """Reglas de estudios para la web y su MCP, que no las repiten en JS."""
    return {
        nombre: {
            "grupos": list(nivel.grupos),
            "por_confirmar": {g: POR_CONFIRMAR[g] for g in nivel.grupos if g in POR_CONFIRMAR},
            "interna_sin_titulo": list(_INTERNA_SIN_TITULO.get(nombre, ())),
            "doctorado": nivel.doctorado,
        }
        for nombre, nivel in NIVELES.items()
    }


# Turnos de acceso. El PAG desglosa las plazas convocadas y la suma cuadra siempre.
TURNOS: dict[str, str] = {
    "libre": "plazas_libres > 0",
    "interna": "plazas_internas > 0",
    "discapacidad": (
        "(COALESCE(plazas_discapacidad_general, 0) "
        "+ COALESCE(plazas_discapacidad_intelectual, 0)) > 0"
    ),
}

_ALIAS_TURNO = {
    "libres": "libre",
    "turno libre": "libre",
    "acceso libre": "libre",
    "internas": "interna",
    "promocion interna": "interna",
    "promocion": "interna",
    "discapacidad general": "discapacidad",
    "discapacidad intelectual": "discapacidad",
}


def resolver_turno(value: str | None) -> str | None:
    if not value:
        return None
    key = norm(value).replace("-", " ")
    turno = key if key in TURNOS else _ALIAS_TURNO.get(key)
    if turno is None:
        raise UsageError("turno no reconocido; usa uno de: " + ", ".join(TURNOS))
    return turno


AVISO_SIN_GRUPO = (
    "--incluir-sin-grupo: también salen convocatorias sin grupo conocido (grupo_codigo "
    "vacío); el anuncio no lo dice y hay que mirarlo en las bases"
)


def clausula_grupo(
    codigos: tuple[str, ...] | list[str], prefix: str = "", sin_grupo: bool = False
) -> tuple[str, list[str]]:
    """Cláusula SQL de grupo para ``--grupo`` y ``--mi-nivel``.

    Una convocatoria del BOE con plazas de varios grupos tiene ``grupo_codigo`` vacío y los
    grupos en ``raw_json`` (``$.grupos``): encaja si alguno coincide. Con ``sin_grupo``
    también entran las que no tienen ningún grupo conocido.
    """
    marks = ", ".join("?" for _ in codigos)
    vacio = f"({prefix}grupo_codigo IS NULL OR {prefix}grupo_codigo = '')"
    partes = [
        f"{prefix}grupo_codigo IN ({marks})",
        f"({vacio} AND EXISTS (SELECT 1 FROM json_each({prefix}raw_json, '$.grupos') "
        f"WHERE value IN ({marks})))",
    ]
    if sin_grupo:
        # Sin ningún grupo conocido, o con alguna plaza cuyo grupo no se sabe.
        partes.append(
            f"({vacio} AND (COALESCE(json_array_length({prefix}raw_json, '$.grupos'), 0) = 0 "
            f"OR json_extract({prefix}raw_json, '$.grupo_incompleto') = 1))"
        )
    return "(" + " OR ".join(partes) + ")", [*codigos, *codigos]


def clausulas(
    nivel: Nivel | None, turno: str | None, prefix: str = "", sin_grupo: bool = False
) -> tuple[list[str], list[str]]:
    """Cláusulas SQL para ``--mi-nivel`` y ``--turno``. ``prefix`` es el alias de la tabla
    de convocatorias (``"c."`` en las consultas con JOIN)."""
    clauses: list[str] = []
    params: list[str] = []
    if nivel is not None:
        clause, grupo_params = clausula_grupo(nivel.grupos, prefix, sin_grupo)
        clauses.append(clause)
        params.extend(grupo_params)
        if not nivel.doctorado:
            clauses.append(f"NOT exige_doctorado({prefix}titulacion)")
    if turno is not None:
        condition = TURNOS[turno]
        if prefix:
            condition = re.sub(r"\bplazas_", f"{prefix}plazas_", condition)
        clauses.append(condition)
    return clauses, params
