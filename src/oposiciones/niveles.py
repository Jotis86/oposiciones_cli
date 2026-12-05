"""Filtros personales orientativos: nivel de titulación del usuario y turno de las plazas.

``--mi-nivel`` compara el **nivel** de titulación, no el título concreto: un Grado en Derecho
encaja por nivel en una plaza A1 de Enfermería, aunque no permita presentarse. Por eso el
filtro siempre va acompañado de un aviso.

Reglas (EBEP, art. 76 y disp. trans. 3.ª): un título superior permite los grupos inferiores.
El PAG no distingue el grupo B, que queda dentro de C1 (ver ``db.GRUPO_EQUIVALENTE``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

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


_UNIVERSITARIO = ("A1", "A2", "C1", "C2", "SIN")

NIVELES: dict[str, Nivel] = {
    "doctorado": Nivel("doctorado", _UNIVERSITARIO, doctorado=True),
    "master": Nivel("master", _UNIVERSITARIO),
    "grado": Nivel("grado", _UNIVERSITARIO),
    "licenciatura": Nivel("licenciatura", _UNIVERSITARIO),
    "diplomatura": Nivel("diplomatura", ("A2", "C1", "C2", "SIN")),
    "tecnico-superior": Nivel("tecnico-superior", ("C1", "C2", "SIN")),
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
