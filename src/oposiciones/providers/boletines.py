"""En qué boletín están las bases de una convocatoria que el BOE solo anuncia.

El BOE usa fórmulas fijas: "En el «Boletín Oficial de la Provincia de Lugo» número 95, de 22 de
mayo de 2026, se han publicado las bases…" y, si hubo cambios, "Dichas bases fueron rectificadas
en los términos publicados en el «…» número…". Solo se da lo que dice el anuncio: sin número o
sin fecha, ``None``. ``url`` es la página del boletín y ``url_fecha``, si ese boletín tiene una
dirección por día, la del día citado; ninguna es la del anuncio, que no se ha leído. No se enlaza
por número porque el BOE a veces lo cita mal (BOE-A-2026-25676: dice 209 y es el 210).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from ..normalize import clean_text, norm

# Página del BOE con los enlaces a todos los boletines: para los que no están en la tabla.
DIRECTORIO = "https://www.boe.es/legislacion/otros_diarios_oficiales.php"

# Direcciones de esa misma página, comprobadas el 23/12/2026 (Cádiz y Girona, las del directorio
# de administracion.gob.es, porque la del BOE no lleva al boletín). Cuenca no está: la dirección
# que dan los dos directorios responde 404. La de Castellón que dan los directorios pide usuario:
# esta es la portada pública, con el buscador en el menú.
_PROVINCIAS = {
    "a coruna": "https://bop.dacoruna.gal/bopportal/",
    "albacete": "https://bop.dipualba.es/",
    "alicante": "https://sede.diputacionalicante.es/consultas-bop/",
    "almeria": "https://www.dipalme.org/Servicios/cmsdipro/index.nsf/bop_view.xsp?p=dipalme",
    "avila": "https://www.diputacionavila.es/boletin-oficial/",
    "badajoz": "https://www.dip-badajoz.es/bop/",
    "barcelona": "https://bop.diba.cat/",
    "burgos": "https://bopbur.diputaciondeburgos.es/",
    "caceres": "https://bop.dip-caceres.es/bop/index.html",
    "cadiz": "https://www.bopcadiz.es/",
    "castellon": "https://bop.dipcas.es/PortalBOP/informacion/?application.home=",
    "ciudad real": "https://bop.dipucr.es/",
    "cordoba": "https://bop.dipucordoba.es/",
    "girona": "https://www.ddgi.cat/bop/",
    "granada": "https://www.dipgra.es/bop/",
    "guadalajara": "https://boletin.dguadalajara.es/",
    "huelva": "https://sede.diphuelva.es/servicios/bop",
    "huesca": "https://bop.dphuesca.es/",
    "jaen": "https://bop.dipujaen.es/",
    "las palmas": "https://www.boplaspalmas.com/",
    "leon": "https://bop.dipuleon.es/",
    "lleida": "https://ebop.diputaciolleida.cat/bop/",
    "lugo": "https://www.deputacionlugo.gal/boletin-oficial-da-provincia-de-lugo",
    "malaga": "https://www.bopmalaga.es/",
    "ourense": "https://bop.depourense.es/portal/",
    "palencia": "https://www.diputaciondepalencia.es/servicios/boletin-oficial-provincia",
    "pontevedra": "https://boppo.depo.gal/es",
    "salamanca": "https://sede.diputaciondesalamanca.gob.es/BOP/",
    "santa cruz de tenerife": "https://www.bopsantacruzdetenerife.es/",
    "segovia": "https://www.dipsegovia.es/bop",
    "sevilla": "https://www.dipusevilla.es/bop/",
    "soria": "https://bop.dipsoria.es/",
    "tarragona": "https://www.dipta.cat/bopt/",
    "teruel": "https://www.dpteruel.es/boletines.htm",
    "toledo": "https://bop.diputoledo.es/webEbop/inicio.jsp",
    "valencia": "https://bop.dival.es/bop/drvisapi.dll",
    "valladolid": "https://bop.sede.diputaciondevalladolid.es/",
    "zamora": "https://www.diputaciondezamora.es/opencms/servicios/BOP/bop/index.html",
    "zaragoza": "https://bop.dpz.es/BOPZ/",
}
_OTROS = {
    "boletin oficial de aragon": "https://www.boa.aragon.es/",
    "boletin oficial de bizkaia": "https://www.bizkaia.eus/es/bob",
    "boletin oficial de canarias": "https://www.gobiernodecanarias.org/boc/",
    "boletin oficial de cantabria": "https://boc.cantabria.es/boces/",
    "boletin oficial de castilla y leon": "https://bocyl.jcyl.es/portada.do",
    "boletin oficial de gipuzkoa": "https://egoitza.gipuzkoa.eus/es/bog",
    "boletin oficial de islas baleares": "https://www.caib.es/eboibfront/?lang=es",
    "boletin oficial de las illes balears": "https://www.caib.es/eboibfront/?lang=es",
    "boletin oficial de la ciudad autonoma de melilla": "https://bomemelilla.es/",
    "boletin oficial de la comunidad de madrid": "https://www.bocm.es/",
    "boletin oficial de la junta de andalucia": "https://www.juntadeandalucia.es/eboja",
    "boletin oficial de la region de murcia": "https://www.borm.es/",
    "boletin oficial de la rioja": "https://www.larioja.org/bor/es",
    "boletin oficial de navarra": "https://bon.navarra.es/es/inicio",
    "boletin oficial del pais vasco":
        "https://www.euskadi.eus/y22-bopv/es/bopv2/datos/Ultimo.shtml",
    "boletin oficial del principado de asturias": "https://miprincipado.asturias.es/bopa",
    "boletin oficial del territorio historico de alava":
        "https://www.araba.eus/botha/Inicio/SGBO5001.aspx",
    "diari oficial de la generalitat de catalunya": "https://dogc.gencat.cat/es/inici/",
    "diari oficial de la generalitat valenciana": "https://dogv.gva.es/es/inici",
    "diario oficial de castilla la mancha": "https://docm.jccm.es/portaldocm/sumario.do",
    "diario oficial de extremadura": "https://doe.juntaex.es/",
    "diario oficial de galicia":
        "https://www.xunta.gal/diario-oficial-galicia/portalPublicoHome.do?lang=es",
}

# Dirección del boletín de un día. Comprobadas el 23/12/2026 abriendo todas las fechas citadas.
_DIPUTACION = "publica/consulta-de-bops/buscador/BOP-{d}-{m}-{a}/"
_POR_FECHA = {
    "boletin oficial de la comunidad de madrid":
        "https://www.bocm.es/search-day-month?field_date%5Bdate%5D={d}%2F{m}%2F{a}",
    "boletin oficial de la provincia de badajoz":
        "https://www.dip-badajoz.es/bop/index.php?FechaSolicitada={a}{m}{d}",
    "boletin oficial de la provincia de barcelona": "https://bop.diba.cat/anteriors/{a}-{m}-{d}",
    "boletin oficial de la provincia de ciudad real": "https://bop.dipucr.es/bop/{a}/{m}/{d}",
    "boletin oficial de la provincia de cordoba": "https://bop.dipucordoba.es/dia/{d}-{m}-{a}",
    "boletin oficial de la provincia de granada": "https://bop.dipgra.es/" + _DIPUTACION,
    "boletin oficial de la provincia de huesca": "https://bop.dphuesca.es/" + _DIPUTACION,
    "boletin oficial de la provincia de leon": "https://bop.dipuleon.es/" + _DIPUTACION,
    "boletin oficial de la provincia de pontevedra":
        "https://boppo.depo.gal/detalle/-/boppo/{a}/{m}/{d}",
    "boletin oficial del principado de asturias":
        "https://miprincipado.asturias.es/bopa-sumario"
        "?p_p_id=pa_sede_bopa_web_portlet_SedeBopaSummaryWeb&p_p_lifecycle=0&p_p_state=normal"
        "&p_p_mode=view&p_r_p_summaryDate={d}%2F{m}%2F{a}&p_r_p_summaryIsSearch=false",
}

_MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
    "octubre", "noviembre", "diciembre",
)
# «Boletín…» (BOC), número 233, de fecha 19 de noviembre de 2026
_CITA = (
    r"«(?P<boletin>[^»]{5,90})»(?:\s*\([A-Z]{2,8}\))?"
    r"(?:,?\s*(?:número|núm\.|n\.º)\s*(?P<numero>\d[\d.]*))?"
    r"(?:,?\s*de\s+(?:fecha\s+)?(?P<dia>\d{1,2}) de (?P<mes>" + "|".join(_MESES) + r")"
    r" de (?P<anio>\d{4}))?"
)
_CITAS = re.compile(_CITA, re.IGNORECASE)
_SIN_GRUPOS = re.sub(r"\?P<\w+>", "?:", _CITA)
_LISTA = rf"(?P<citas>{_SIN_GRUPOS}(?:,?\s+y\s+en el\s+{_SIN_GRUPOS})*)"
# Con rectificación, la primera frase recuerda dónde salieron las bases: manda sobre la otra.
_SEGUN = re.compile(rf"según las bases publicadas en el {_LISTA}", re.IGNORECASE)
_PUBLICADAS = re.compile(
    rf"\bEn el {_LISTA},?\s+(?:se han? publicado|se publicaron|se publicó)\s+"
    r"(?:íntegramente\s+)?(?:las bases|la convocatoria)\b",
    re.IGNORECASE,
)
_RECTIFICADAS = (
    re.compile(rf"rectificadas en los términos publicados en el {_LISTA}", re.IGNORECASE),
    re.compile(
        rf"\bEn el {_LISTA},?\s+se han? publicado (?:un )?anuncio de rectificación",
        re.IGNORECASE,
    ),
)
# Un anuncio más largo trae sus propias bases: lo que cite es otra cosa.
_MAX_ANUNCIO = 6000


def enlace(boletin: str) -> str:
    """Página del boletín; si no se conoce, la del BOE que enlaza a todos."""
    clave = norm(boletin)
    provincia = re.search(r"\bprovincia de (.+)$", clave)
    url = _PROVINCIAS.get(provincia.group(1)) if provincia else _OTROS.get(clave)
    return url or DIRECTORIO


def enlace_fecha(boletin: str, fecha: str | None) -> str | None:
    """Página del boletín de ese día (``AAAA-MM-DD``), si tiene una dirección conocida."""
    plantilla = _POR_FECHA.get(norm(boletin))
    if not plantilla or not fecha:
        return None
    anio, mes, dia = fecha.split("-")
    return plantilla.replace("{a}", anio).replace("{m}", mes).replace("{d}", dia)


def _fecha(cita: re.Match[str]) -> str | None:
    if not cita["dia"]:
        return None
    try:
        mes = _MESES.index(cita["mes"].lower()) + 1
        return date(int(cita["anio"]), mes, int(cita["dia"])).isoformat()
    except ValueError:
        return None


def _leer(citas: str) -> list[dict[str, Any]]:
    return [
        {
            "boletin": cita["boletin"],
            "numero": cita["numero"].rstrip(".") if cita["numero"] else None,
            "fecha": _fecha(cita),
            "url": enlace(cita["boletin"]),
            "url_fecha": enlace_fecha(cita["boletin"], _fecha(cita)),
        }
        for cita in _CITAS.finditer(citas)
        if "estado" not in norm(cita["boletin"])
    ]


def extraer_bases(texto: str) -> dict[str, Any] | None:
    """Boletín, número y fecha de las bases, y los de sus rectificaciones."""
    plano = clean_text(texto)
    if len(plano) >= _MAX_ANUNCIO:
        return None
    match = _SEGUN.search(plano) or _PUBLICADAS.search(plano)
    publicadas = _leer(match["citas"]) if match else []
    if not publicadas:
        return None
    rectificaciones = [
        cita for patron in _RECTIFICADAS for m in patron.finditer(plano)
        for cita in _leer(m["citas"])
    ]
    return {**publicadas[0], "tambien_en": publicadas[1:], "rectificaciones": rectificaciones}
