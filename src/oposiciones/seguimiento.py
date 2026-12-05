"""Seguimiento de una convocatoria en el BOE: admitidos, examen, aprobados, nombramientos.

No hay un identificador que una los anuncios posteriores con su convocatoria. Pero esos
anuncios la citan con su fecha: "…convocadas por Resolución de 22 de diciembre de 2025 (BOE
de 29 de diciembre)…". El vínculo se confirma así, no por parecido del título:

1. Se recorre el sumario de cada día (secciones 2A y 2B) desde la publicación.
2. Candidatos: mismo departamento, título con palabras de seguimiento ("admitidos",
   "aprobados", "nombra"...) y alguna palabra propia de la convocatoria (el cuerpo, la
   universidad...).
3. Confirmación: el texto del candidato cita la fecha de la convocatoria original (o su
   identificador del BOE) **y** nombra lo que la distingue (el cuerpo, la universidad...).
   La fecha sola no basta: un ministerio puede convocar varios cuerpos el mismo día (pasó
   con Inspectores e Ingenieros Técnicos del SOIVRE, ambos del 22 de diciembre de 2025).
   Sin las dos cosas, no se muestra.

Solo cubre lo que se publica en el BOE: sobre todo convocatorias estatales. En las locales y
autonómicas el BOE suele publicar solo el anuncio inicial.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from .errors import OfflineError, OposicionesError, UpstreamError
from .http import Fetcher
from .normalize import clean_text, norm, parse_date
from .providers import boe

MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "octubre", "noviembre", "diciembre",
)
SECCIONES = ("2A", "2B")

_SEGUIMIENTO = re.compile(
    r"admitid|excluid|aprobad|calificaci|puntuaci|nombra|lugar,? fecha|fecha,? lugar|"
    r"fecha y hora|celebraci[oó]n del|ejercicio|tribunal|[oó]rgano de selecci|"
    r"correcci[oó]n de errores|se corrigen|modifica|adjudica|destinos|pr[aá]cticas|"
    r"relaci[oó]n (definitiva|provisional)|superado",
    re.IGNORECASE,
)

_TIPOS = (
    ("correccion", re.compile(r"correcci[oó]n de errores|se corrigen errores", re.I)),
    ("admitidos_provisional", re.compile(r"provisional\w* de (personas )?admitid|admitid\w*[^.]{0,40}provisional", re.I)),  # noqa: E501
    ("admitidos_definitiva", re.compile(r"definitiv\w* de (personas )?admitid|admitid\w*[^.]{0,40}definitiv", re.I)),  # noqa: E501
    ("admitidos", re.compile(r"admitid|excluid", re.I)),
    ("examen", re.compile(r"lugar,? fecha|fecha,? lugar|fecha y hora|celebraci[oó]n del|primer ejercicio", re.I)),  # noqa: E501
    ("aprobados", re.compile(r"aprobad|superad|calificaci|puntuaci", re.I)),
    ("tribunal", re.compile(r"tribunal|[oó]rgano de selecci", re.I)),
    ("nombramiento", re.compile(r"nombra|funcionari\w+ de carrera|en pr[aá]cticas", re.I)),
    ("destinos", re.compile(r"adjudica|destinos", re.I)),
)

# Palabras que no distinguen una convocatoria de otra del mismo organismo.
_GENERICAS = set(
    """resolucion orden subsecretaria secretaria direccion general ministerio departamento
    convoca convocan convocado convocados convocatoria proceso procesos selectivo selectivos
    pruebas ingreso acceso sistema libre promocion interna cuerpo cuerpos escala escalas
    plaza plazas personal funcionario funcionaria funcionarios laboral fijo estabilizacion
    turno general oposicion concurso publica publican relacion aprueba aprueban fecha lugar
    hora ejercicio ejercicios admitidas admitidos excluidas excluidos aprobadas aprobados
    definitiva provisional personas aspirantes nombran nombra tribunal calificador
    correccion errores modifica para del de la las los por que con en se al una uno un el
    and categoria especialidad especialidades grupo subgrupo carrera practicas mediante
    administracion estado publico publicos superior superiores tecnico tecnicos
    """.split()
) | set(MESES)


def fecha_larga(value: date) -> str:
    return f"{value.day} de {MESES[value.month - 1]} de {value.year}"


@dataclass
class Original:
    """La convocatoria que se sigue, tal como aparece en el BOE."""

    boe_id: str
    titulo: str
    departamento: str
    fecha_disposicion: date | None
    fecha_publicacion: date | None

    @property
    def palabras(self) -> set[str]:
        return _palabras(self.titulo)

    def citas(self) -> list[str]:
        """Formas en que un anuncio posterior cita esta convocatoria."""
        citas = [self.boe_id.casefold()]
        if self.fecha_disposicion:
            d = self.fecha_disposicion
            citas.append(norm(fecha_larga(d)))
            # Órdenes: "Orden HFP/123/2025, de 22 de diciembre".
            citas.append(norm(f"/{d.year}, de {d.day} de {MESES[d.month - 1]}"))
        return citas


def _palabras(titulo: str) -> set[str]:
    return {
        token for token in norm(titulo).split()
        if len(token) >= 4 and not token.isdigit() and token not in _GENERICAS
    }


def original_desde_documento(documento: dict[str, Any]) -> Original:
    return Original(
        boe_id=documento["boe_id"],
        titulo=documento.get("titulo") or "",
        departamento=documento.get("organismo") or "",
        fecha_disposicion=parse_date(documento.get("fecha_disposicion")),
        fecha_publicacion=parse_date(documento.get("fecha_publicacion")),
    )


def clasificar(titulo: str) -> list[str]:
    tipos = [nombre for nombre, patron in _TIPOS if patron.search(titulo)]
    if "admitidos_provisional" in tipos or "admitidos_definitiva" in tipos:
        tipos = [t for t in tipos if t != "admitidos"]
    return tipos or ["otro"]


def _mismo_organismo(item: dict[str, Any], original: Original) -> bool:
    if norm(item.get("departamento")) == norm(original.departamento):
        return True
    # En la Administración del Estado los funcionarios de carrera los nombra Función Pública
    # (sección 2A), no el ministerio que convocó.
    return item.get("seccion") == "2A" and "funcion publica" in norm(item.get("departamento"))


def es_candidato(item: dict[str, Any], original: Original) -> bool:
    titulo = item.get("titulo") or ""
    if item.get("boe_id") == original.boe_id:
        return False
    if not _mismo_organismo(item, original):
        return False
    if not _SEGUIMIENTO.search(titulo):
        return False
    # Alguna palabra propia de la convocatoria (cuerpo, universidad, ayuntamiento...), o
    # la cita de su fecha ya en el título.
    if _palabras(titulo) & original.palabras:
        return True
    return any(cita in norm(titulo) for cita in original.citas()[1:])


# Proporción de palabras propias de la convocatoria que debe nombrar el anuncio.
_COBERTURA_MINIMA = 0.75


def confirmar(texto: str, original: Original, titulo: str = "") -> str | None:
    """Frase del anuncio que cita la convocatoria original, o None si no la cita o si el
    anuncio no nombra lo que distingue a la convocatoria (ver el docstring del módulo)."""
    citas = original.citas()
    propias = original.palabras
    for frase in re.split(r"(?<=[.;])\s+|\n+", texto):
        plana = norm(frase)
        if original.boe_id.casefold() in frase.casefold() or any(c in plana for c in citas[1:]):
            # La fecha sola podría ser de otro acto: se exige que la frase hable de convocar.
            if original.boe_id.casefold() in frase.casefold():
                return clean_text(frase)[:300]
            # La fecha tiene que citar un acto ("Resolución de 22 de diciembre de 2025",
            # "Orden …/2025, de 22 de diciembre") o hablar de la convocatoria; una fecha suelta
            # puede ser de otra cosa.
            cita_acto = any(
                re.search(rf"\b(resolucion|orden)\b[^.;]{{0,60}}{re.escape(c)}", plana)
                for c in citas[1:]
            )
            if not cita_acto and not re.search(r"convoca|convocatoria", plana):
                continue
            nombradas = propias & _palabras(f"{titulo} {frase}")
            if propias and len(nombradas) / len(propias) < _COBERTURA_MINIMA:
                continue
            return clean_text(frase)[:300]
    return None


_FECHA_EXAMEN = re.compile(
    r"\b(\d{1,2}) de (" + "|".join(MESES) + r") de (\d{4})\b", re.IGNORECASE
)


def fecha_examen(texto: str, publicado: date) -> tuple[str, str] | None:
    """Fecha del ejercicio si el anuncio la da: (ISO, frase). Solo fechas posteriores a la
    publicación del anuncio, en frases que hablan de celebrar el ejercicio."""
    for frase in re.split(r"(?<=[.;])\s+|\n+", texto):
        plana = norm(frase)
        if not re.search(r"celebrar|tendra lugar|se realizara|ejercicio|prueba", plana):
            continue
        for match in _FECHA_EXAMEN.finditer(frase):
            day, month, year = int(match.group(1)), match.group(2).casefold(), int(match.group(3))
            try:
                when = date(year, MESES.index(month) + 1, day)
            except ValueError:
                continue
            if when > publicado:
                return when.isoformat(), clean_text(frase)[:300]
    return None


@dataclass
class Revision:
    eventos: list[dict[str, Any]]
    revisado_hasta: date | None
    dias: int
    candidatos: int
    avisos: list[str]


def revisar(
    fetcher: Fetcher,
    original: Original,
    desde: date,
    hasta: date,
    progreso: Callable[[date, int, int], None] | None = None,
) -> Revision:
    """Recorre los sumarios de ``desde`` a ``hasta`` (incluidos) y devuelve los anuncios
    confirmados. Si un día falla, se para ahí: ``revisado_hasta`` es el último día completo."""
    eventos: list[dict[str, Any]] = []
    avisos: list[str] = []
    revisado: date | None = None
    candidatos = 0
    total = max(0, (hasta - desde).days + 1)
    dia = desde
    dias = 0
    while dia <= hasta:
        if progreso:
            progreso(dia, dias, total)
        if dia.weekday() == 6:  # domingo: no hay BOE
            revisado, dia, dias = dia, dia + timedelta(days=1), dias + 1
            continue
        try:
            fetched = boe.fetch_sumario(fetcher, dia)
            items = (
                boe.items(boe.parse_sumario(fetched.body), SECCIONES)
                if fetched is not None
                else []
            )
            for item in items:
                if not es_candidato(item, original):
                    continue
                candidatos += 1
                documento = boe.fetch_document(fetcher, item["boe_id"])
                evidencia = confirmar(
                    documento["texto"], original, documento.get("titulo") or item["titulo"]
                )
                if evidencia is None:
                    continue
                eventos.append(_evento(item, documento, evidencia, dia))
        except OfflineError:
            avisos.append(
                f"modo offline: no hay copia del BOE del {dia.isoformat()}; la revisión "
                "sigue desde ahí la próxima vez"
            )
            break
        except (UpstreamError, OposicionesError) as error:
            avisos.append(
                f"no se pudo revisar el BOE del {dia.isoformat()} ({error.message}); la "
                "revisión sigue desde ahí la próxima vez"
            )
            break
        revisado, dia, dias = dia, dia + timedelta(days=1), dias + 1
    return Revision(eventos, revisado, dias, candidatos, avisos)


def _evento(
    item: dict[str, Any], documento: dict[str, Any], evidencia: str, dia: date
) -> dict[str, Any]:
    titulo = documento.get("titulo") or item.get("titulo") or ""
    evento: dict[str, Any] = {
        "fecha": dia.isoformat(),
        "boe_id": item["boe_id"],
        "tipos": clasificar(titulo),
        "titulo": titulo,
        "url": documento.get("url_html") or item.get("url_html"),
        "evidencia": evidencia,
        "fecha_examen": None,
    }
    if "examen" in evento["tipos"] or "admitidos_provisional" in evento["tipos"]:
        examen = fecha_examen(documento.get("texto") or "", dia)
        if examen:
            evento["fecha_examen"], evento["examen_evidencia"] = examen
    return evento
