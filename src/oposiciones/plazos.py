"""Fecha de cierre estimada de un plazo en días hábiles o naturales (Ley 39/2015, art. 30).

Es una estimación: descuenta sábados, domingos y festivos nacionales, pero no los
autonómicos ni los locales, que también son inhábiles. Por eso las convocatorias cuyo cierre
se calcula así se marcan como estimadas y remiten a las bases.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from functools import lru_cache

# plazo_id de los plazos con fin estimado (convocatorias que vienen del BOE).
PLAZO_ESTIMADO = "boe-estimado"

_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
          "octubre", "noviembre", "diciembre")
_FECHA = rf"(\d{{1,2}}) de ({'|'.join(_MESES)})(?: de (\d{{4}}))?"
# «el», «a las 14.00 horas del».
_EL = r"(?:(?: a)? las [\d:.]+(?: horas)? del| el)"
# Hasta 250 caracteres de la misma frase; el punto de «14.00» no la acaba.
_SIGUE = r"(?:[^.]|\.(?=\d)){0,250}?"
_DE_SOLICITUDES = (
    r"(?:plazo (?:de|para)(?: la)? (?:presentaci[oó]n|presentar)[^.]{0,60}?(?:solicitud|instancia)|"
    r"(?:solicitud|instancia)[^.]{0,80}?\bpresentar)"
)
_ACABA = rf"(?:finaliza|termina|acaba|concluye)(?:r[aá]|ndo)?{_EL}"
_ENTRE_FECHAS = re.compile(
    rf"{_DE_SOLICITUDES}{_SIGUE}\b(?:del?|desde(?: el)?|entre(?: el| los)?|"
    rf"(?:inicia|comienza|empieza|(?:inicia|comenza|empeza)r[aá]|iniciando|comenzando|empezando) el)(?: d[ií]as?)? {_FECHA},? "
    rf"(?:al|y(?: el)?|(?:y )?hasta{_EL}|(?:y )?{_ACABA})(?: d[ií]a)? {_FECHA}",
    re.IGNORECASE,
)
_HASTA_FECHA = re.compile(
    rf"{_DE_SOLICITUDES}{_SIGUE}\b(?:hasta{_EL}|{_ACABA})(?: d[ií]a)? {_FECHA}", re.IGNORECASE
)
_OTRO_TRAMITE = re.compile(
    r"recurso(?!s humanos)|reclamaci|alegaci|subsan|\bresolver\b|lista (?:provisional|definitiva)", re.IGNORECASE
)


def _fecha(dia: str, mes: str, anio: str | None) -> date | None:
    try:
        return date(int(anio or 0), _MESES.index(mes.lower()) + 1, int(dia))
    except ValueError:
        return None


def fechas_del_plazo(texto: str, publicado: date) -> tuple[date, date, str] | None:
    """(inicio, fin, frase) si el anuncio dice hasta qué día se presentan las solicitudes.

    Lo usan los boletines autonómicos: una fecha escrita vale más que contar los días. Si solo da la
    del cierre, el plazo empieza al día siguiente de publicarse."""
    for patron in (_ENTRE_FECHAS, _HASTA_FECHA):
        for m in patron.finditer(texto):
            if _OTRO_TRAMITE.search(m.group()):
                continue
            *antes, dia, mes, anio = m.groups()
            fin = _fecha(dia, mes, anio)
            inicio = publicado + timedelta(days=1)
            if fin and antes:
                desde = _fecha(antes[0], antes[1], antes[2] or anio)
                # «del 14 de diciembre al 15 de enero de 2027»: empieza el año anterior.
                if desde and not antes[2] and desde > fin:
                    desde = desde.replace(year=desde.year - 1)
                if not desde or desde > fin:
                    continue
                inicio = desde
            if fin and fin > publicado:
                return inicio, fin, " ".join(m.group().split())
    return None


def _pascua(year: int) -> date:
    """Domingo de Pascua (algoritmo anónimo gregoriano)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    lc = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * lc) // 451
    month = (h + lc - 7 * m + 114) // 31
    day = (h + lc - 7 * m + 114) % 31 + 1
    return date(year, month, day)


@lru_cache(maxsize=32)
def festivos_nacionales(year: int) -> frozenset[date]:
    """Festivos comunes a toda España: no incluye los que fija cada comunidad (Jueves Santo,
    San José, Lunes de Pascua…) ni los locales."""
    fijos = [(1, 1), (1, 6), (5, 1), (8, 15), (10, 12), (11, 1), (12, 6), (12, 8), (12, 25)]
    return frozenset(
        [date(year, mes, dia) for mes, dia in fijos] + [_pascua(year) - timedelta(days=2)]
    )


def es_habil(dia: date) -> bool:
    return dia.weekday() < 5 and dia not in festivos_nacionales(dia.year)


def cierre_estimado(publicado: date, dias: int, tipo: str, prorroga: bool = False) -> date:
    """Último día de un plazo de ``dias`` hábiles o naturales "a contar desde el día
    siguiente al de la publicación".

    Si un plazo en naturales acaba en día inhábil, la ley lo prorroga al primer hábil
    siguiente (art. 30.5). Por prudencia, por defecto **no** se prorroga: es la fecha que
    publica el PAG y la que no hace llegar tarde a nadie. ``prorroga=True`` da la legal.
    Medido con 627 convocatorias del PAG con anuncio en el BOE (diciembre de 2026): con la
    prórroga, 103 cierres en naturales salían un día después de la fecha oficial."""
    if dias < 1:
        raise ValueError("el plazo debe ser de al menos un día")
    if tipo.startswith("natural"):
        fin = publicado + timedelta(days=dias)
        while prorroga and not es_habil(fin):
            fin += timedelta(days=1)
        return fin
    fin, contados = publicado, 0
    while contados < dias:
        fin += timedelta(days=1)
        if es_habil(fin):
            contados += 1
    return fin


def cierre_estimado_meses(publicado: date, meses: int, prorroga: bool = False) -> date:
    """Último día de un plazo de ``meses`` "a contar desde el día siguiente al de la
    publicación" (art. 30.4): acaba el mismo día del mes de vencimiento en que se publicó; si
    ese mes no tiene ese día, el último del mes. Si cae en inhábil, la ley lo prorroga al
    primer hábil siguiente; como en ``cierre_estimado``, solo con ``prorroga=True``."""
    if meses < 1:
        raise ValueError("el plazo debe ser de al menos un mes")
    total = publicado.month - 1 + meses
    year, month = publicado.year + total // 12, total % 12 + 1
    fin = date(year, month, min(publicado.day, calendar.monthrange(year, month)[1]))
    while prorroga and not es_habil(fin):
        fin += timedelta(days=1)
    return fin
