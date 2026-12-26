"""Convocatorias nuevas desde el sumario diario del BOE.

El PAG no recoge todo: en el otoño de 2026 tenía alrededor del 16 % de las convocatorias de
ayuntamientos y diputaciones que se anunciaron en el BOE, y tardaba de 1 a 3 días en incorporar
las estatales. Por ley, las convocatorias locales se anuncian en el BOE (el plazo cuenta desde
ese anuncio), así que el sumario de la sección 2B es la fuente más completa y más rápida.

Cada anuncio se convierte en una ficha con la forma de las del PAG:

- ``referencia`` es el identificador del BOE (``BOE-A-…``), ``fuente`` es ``BOE``.
- Organismo y provincia salen del título ("…del Ayuntamiento de Utebo (Zaragoza), referente a
  la convocatoria para proveer…"); las plazas, el plazo, el grupo y la titulación, del texto.
- El cierre se **estima** contando hábiles o naturales desde el día siguiente a la
  publicación (``plazos.cierre_estimado``) y se marca como estimado.

Si el PAG ya tiene la convocatoria (mismo identificador del BOE), se usa la del PAG.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from .. import geografia
from ..errors import ApiChangedError, BlockedError, OfflineError, OposicionesError
from ..http import Fetcher
from ..normalize import clean_text, norm, parse_date, search_text
from ..plazos import PLAZO_ESTIMADO, cierre_estimado, cierre_estimado_meses
from . import boe, grupos
from . import correcciones as corr
from .pdf import analyze_text

_NUEVA = re.compile(
    r"referente a la convocatoria para proveer|"
    r"por la que se convoca\w* (?:el |los |un |una )?(?:proceso|procesos|pruebas|"
    r"concurso[- ]oposici|oposici)|"
    r"se convoca\w* (?:proceso|procesos|pruebas) selectiv|"
    # Convocatorias publicadas en un boletín autonómico y anunciadas en el BOE: "se publica la
    # convocatoria del proceso selectivo / de concurso oposición / del proceso excepcional de
    # estabilización", "se publican los procedimientos selectivos de ingreso".
    r"se publica\w* (?:(?:la )?convocatoria de(?:l)? |los )(?:proceso|procedimiento|"
    r"concurso[- ]oposici|oposici)",
    re.IGNORECASE,
)
# Lo que no es una convocatoria nueva de acceso: correcciones, listas de un proceso en
# marcha, provisión de puestos entre funcionarios (libre designación, traslados).
_NO_NUEVA = re.compile(
    r"correcci|corrigen|modifica|rectifica|deja\w*(?: parcialmente)? sin efecto|anula|"
    r"relaci[oó]n (?:provisional |definitiva )?de|admitidas y excluidas|puestos? de trabajo|"
    r"libre designaci|traslados|provisi[oó]n de puestos|concurso de m[eé]ritos|"
    r"concurso espec[ií]fico|comisi[oó]n de servicios|vocales",
    re.IGNORECASE,
)
# Exclusiones decididas: los concursos de acceso a cuerpos docentes universitarios exigen
# acreditación previa y el PAG tampoco los recoge.
_EXCLUIDA = re.compile(r"cuerpos docentes universitarios", re.IGNORECASE)
# Anuncios que no son convocatorias de acceso pero tienen palabras de convocatoria: tribunales,
# sorteos, bases comunes, concursos entre quienes ya son del cuerpo (notarías, registros,
# cargos judiciales, vacantes de la jurisdicción militar). Solo evitan el aviso de descarte
# dudoso: no cambian qué se incorpora.
_SIN_ACCESO = re.compile(
    r"tribunal calificador|sorteo|bases comunes|puntuaci[oó]n m[ií]nima|"
    r"renovaci[oó]n de director|curso de inspecci|convoca vacante|"
    r"concurso (?:ordinario )?(?:n\.?\s?º\s?\d+,?\s)?para (?:la provisi[oó]n|proveer)",
    re.IGNORECASE,
)
# Palabras de convocatoria. Un anuncio descartado que las tiene sin que lo explique ninguna
# regla de descarte puede ser una convocatoria con una fórmula nueva: se señala para revisarlo.
_PARECE_CONVOCATORIA = re.compile(r"convoca|selectiv|oposici|para proveer", re.IGNORECASE)
_ORGANISMOS = (
    r"Ayuntamiento|Diputaci[oó]n|Consell|Consejo|Cabildo|Mancomunidad|Mancomunitat|Consorcio|"
    r"Comarca|Junta Vecinal|Entidad Local|Entidad Municipal|Universidad|Universitat|Universidade|Unibertsitatea|"
    r"Patronato|Organismo Aut[oó]nomo|Agencia|Instituto|Servicio|Área Metropolitana|"
    r"Àrea Metropolitana|Gerencia|Agrupaci[oó]n"
)
# El nombre acaba antes de "referente a…"/"por la que…" o de un organismo dependiente
# (", Patronato Municipal…"). Otras comas son parte del nombre: "Ayuntamiento de Castell
# d'Aro, Platja d'Aro i s'Agaró".
_ORGANISMO = re.compile(
    rf",\s+(?:(?:de la|del|de los|de las|de|da|do|das|dos)\s+)?"
    rf"((?:Presidencia de la\s+)?(?:{_ORGANISMOS}).*?)"
    rf"(?=,\s+(?:{_ORGANISMOS})\b|,?\s+referente|,?\s+por la que|,\s+que\s)",
    re.IGNORECASE,
)
# Organismo -> provincia cuando el título no la trae entre paréntesis.
_ORGANISMO_PROVINCIA = re.compile(
    rf"\b(?:{_ORGANISMOS})\b.*?\b(?:de la|de los|de las|del|de|da|do|das|dos)\s+(.+)$",
    re.IGNORECASE,
)
_CATEGORIA = re.compile(
    r"^\s*((?:una|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|\d{1,4}|"
    r"[a-záéíóúñ]+(?: y [a-záéíóúñ]+)?))\s+plazas?\s+(?:de|del)\s+(.+?)"
    # Una coma solo acaba el nombre si detrás viene otra cosa: "Ingeniero/a de Caminos, Canales
    # y Puertos, perteneciente a…", "Fontanero/a, Sepulturero/a y Servicios Múltiples de la…".
    r"(?:,(?=\s+(?:pertenec|por\b|en\b|mediante|de\b|del\b|correspond|vacante|encuadrad|adscrit|"
    r"incluid|integrad|con\b|para\b|a\b|(?:sub)?grupo|(?:sub)?escala|clase|categor|nivel|reservad|"
    r"dotad|personal|funcionari|laboral|turno|siendo|que\b|cuy|una?\b|dos\b|tres\b|\d))|"
    r"\s+de la plantilla|\s+perteneciente|\s+mediante|\s+por el sistema|\.\s|$)",
    re.IGNORECASE,
)
_CUERPO = re.compile(
    r"\b(?:en el|en la|a la|al|en los|en las)\s+((?:Cuerpo|Escala|Subescala|categor[ií]a|"
    r"Carrera)\s+[^,.;]+?)(?:,|\.|;|\s+del Ministerio|\s+de la Administraci[oó]n|$)",
    re.IGNORECASE,
)
# Lo que sigue al cuerpo y dice de qué plazas se trata: ", especialidad de Agentes de la Hacienda
# Pública", ", Subescala de Secretaría, categoría de Entrada", ", para personas con discapacidad
# intelectual". Sin esto, tres convocatorias distintas se titulan igual.
_ESPECIALIDAD = re.compile(
    r",\s+((?:especialidad|subescala|para personas con discapacidad)\b[^.;]*?)"
    r"(?=,?\s+(?:por el|mediante|convocad|en el marco|y se|en la que)\b|\.|;|$)",
    re.IGNORECASE,
)
# "Escala Técnica Superior de Ingeniería, Infraestructuras e Instalaciones": la coma es del nombre.
_SIGUE_LISTA = re.compile(r"(?:,\s+[A-ZÁÉÍÓÚÑ][^,.;]*?)+?\s+[ye]\s+[A-ZÁÉÍÓÚÑ][^,.;]*(?=[,.;]|$)")
# Títulos sin cuerpo ni escala en singular, de más a menos concreto. El último "plazas de…" es el
# bueno: antes puede ir "con reserva de plazas para personas con discapacidad".
_PUESTOS = (
    re.compile(r"\ben (?:los |las )?((?:Cuerpos|Escalas) .+?)(?:, y se |\.?$)", re.IGNORECASE),
    re.compile(
        r".*\bplazas? de (?:las? )?categor[ií]as? de (.+?)"
        r"(?:,? en la Red Sanitaria Militar)?\.?$", re.IGNORECASE
    ),
    re.compile(r".*\bplazas? de (.+?)(?:,? en la Red Sanitaria Militar)?\.?$", re.IGNORECASE),
    re.compile(r"\bcomo (personal laboral.+?)(?:,(?!\s+[A-Z]\d\b)|\.?$)", re.IGNORECASE),
)
# "personal laboral" a secas no dice el puesto: se busca al principio del texto.
_PUESTO_EN_TEXTO = re.compile(
    r"(?:en el puesto|plazas? vacantes? de la categor[ií]a) de ([A-ZÁÉÍÓÚÑ][^,.;]{3,120}?)"
    r"(?=,|\.|;|\s+incluidas?\b|\s+encuadrad)"
)
# «…de la Escala A, Grupo Profesional Titulado/a Universitario. Técnico/a de Proyecto EUNICE, en el…».
_PUESTO_TRAS_GRUPO = re.compile(
    r"\bplazas? de [^\n]{0,200}?\bGrupo Profesional [^.,;\n]{3,60}\. "
    r"([A-ZÁÉÍÓÚÑ][^,.;\n]{3,120}?)(?=, en\b)"
)
# Un anexo por plaza: «Requisitos específicos de la plaza de Asesor/a Jurídico/a del CZFV». Las
# siglas del final son las del organismo.
_PUESTO_EN_ANEXO = re.compile(
    r"^Requisitos espec[ií]ficos de la plaza de ([A-ZÁÉÍÓÚÑ][^\n.;]{3,120}?)"
    r"(?: del? [A-ZÁÉÍÓÚÑ]{3,})?\.?$",
    re.MULTILINE,
)


# Escala, subescala y clase de la plaza: "perteneciente a la escala de Administración
# General, subescala Auxiliar" o "…de Administración Especial, subescala Técnica, clase
# Media". Solo con "perteneciente(s) a la": así no se confunde con la escala de origen que se
# exige en la promoción interna.
_SUBESCALA = re.compile(
    r"pertenecientes?\s+a\s+la\s+escala:?\s+(?:de\s+)?Administraci[oó]n\s+"
    r"(General(?:/Especial)?|Especial)[,;]?\s+subescala:?\s+([A-Za-zÁÉÍÓÚáéíóúñÑ/ ]+?)"
    r"(?:(?:[,;]|,?\s+y)\s+clase:?\s+"
    r"(Servicios? de Extinci[oó]n de Incendios|[A-Za-zÁÉÍÓÚáéíóúñÑ ]+?))?"
    r"(?=\s*[,;.(]|\s+por\s|\s+y\s|\s+mediante|\s+del?\s|\s+en\s|$)",
    re.IGNORECASE,
)
# Grupo de cada subescala de la Administración local (TRRL, RDLeg. 781/1986, arts. 169-172,
# y EBEP, disp. trans. 3.ª). La subescala Subalterna son agrupaciones profesionales (SIN).
# Servicios Especiales (cometidos especiales, oficios) no tiene un grupo fijo (el de Policía
# Local y bomberos lo da la ley autonómica: ``grupos.por_ley``) y la clase Auxiliar de la subescala Técnica puede ser B o C1: no se deducen.
_GRUPO_GENERAL = {
    "tecnica": "A1",
    "gestion": "A2",
    "administrativa": "C1",
    "auxiliar": "C2",
    "subalterna": "SIN",
}
_GRUPO_ESPECIAL_TECNICA = {"superior": "A1", "media": "A2"}
# En Administración General la clase no existe en la ley, pero muchos anuncios la añaden. Si
# no cuadra con la subescala ("subescala Administrativa y clase Auxiliar" para una plaza de
# Auxiliar Administrativo, que es C2), el anuncio se contradice y no se deduce nada.
_CLASE_COHERENTE = {
    "tecnica": {"superior", "tecnica"},
    "gestion": {"media", "gestion"},
    "administrativa": {"administrativa"},
    "auxiliar": {"auxiliar"},
    "subalterna": {"subalterna"},
}


def _grupo_de_subescala(escala: str, subescala: str, clase: str | None) -> str | None:
    escala, subescala, clase = norm(escala), norm(subescala), norm(clase)
    # "Gestión" y "Media" dicen lo mismo, aunque la subescala de Gestión sea de la General.
    if subescala == "gestion" and clase == "media":
        return "A2"
    if escala != "general" and subescala == "tecnica" and clase in _GRUPO_ESPECIAL_TECNICA:
        return _GRUPO_ESPECIAL_TECNICA[clase]
    if escala == "general":
        if clase and clase not in _CLASE_COHERENTE.get(subescala, set()):
            return None
        return _GRUPO_GENERAL.get(subescala)
    return None


_DEDUCIDO = {"subescala": "Deducido de la subescala", "ley": "Fijado por la ley"}


def _texto_deducido(deducido: dict[str, Any]) -> str:
    resto = "; otras plazas sin grupo conocido" if deducido["incompleto"] else ""
    return (
        f"{_DEDUCIDO[deducido['origen']]} ({', '.join(deducido['grupos'])}{resto}): "
        f"{deducido['evidencia']}"
    )[:300]


def _es_laboral(plaza: str) -> bool:
    return bool(re.search(r"\bpersonal laboral\b|\blaboral fij[oa]", plaza, re.IGNORECASE))


def _grupo_de_plaza(
    puesto: str, plaza: str, comunidad: str | None
) -> list[tuple[str, str, str]]:
    """(grupo, origen, evidencia) de cada subescala que cita una plaza; vacío si no se sabe."""
    encontrados: list[tuple[str, str, str]] = []
    coincidencias = list(_SUBESCALA.finditer(plaza))
    for match in coincidencias:
        escala, subescala, clase = (norm(match.group(n)) for n in (1, 2, 3))
        evidencia = clean_text(match.group(0))
        ley = grupos.por_ley(puesto, comunidad, clase)
        if ley:
            encontrados.append((ley[0], "ley", f"{puesto}: {ley[1]}"))
            continue
        grupo = _grupo_de_subescala(escala, subescala, clase)
        if grupo is None and escala.startswith("general"):
            grupo = grupos.por_nombre(puesto, subescala, clase)
        if grupo is None and escala == "especial" and subescala == "tecnica" and not clase:
            grupo = grupos.por_titulo(puesto)
        # "Arquitecto Técnico" (A2) de "clase Superior" (A1): el anuncio se contradice y no se elige.
        por_titulo = grupos.por_titulo(puesto) if subescala == "tecnica" else None
        if grupo is None or (por_titulo and por_titulo != grupo):
            return []
        encontrados.append((grupo, "subescala", evidencia))
    if not coincidencias and not _es_laboral(plaza):
        ley = grupos.por_ley(puesto, comunidad)
        if ley:
            encontrados.append((ley[0], "ley", f"{puesto}: {ley[1]}"))
    return encontrados


def grupo_por_subescala(
    texto: str, comunidad: str | None = None, puesto: str = ""
) -> dict[str, Any] | None:
    """Grupo deducido de la escala, subescala y puesto de cada plaza que cita el anuncio.

    Se mira plaza por plaza (un párrafo "Dos plazas de…" cada una). Una plaza sin subescala
    (personal laboral) o sin grupo fijado por ley (cometidos especiales, oficios, clase que
    contradice la subescala) tiene grupo desconocido: no se adivina. ``puesto`` es el del título,
    para los anuncios sin esos párrafos.

    Devuelve ``None`` si no se conoce el grupo de ninguna plaza. Si no, ``grupos`` son los
    conocidos e ``incompleto`` dice si alguna plaza quedó sin grupo; ``grupo`` solo se da
    cuando todas las plazas son de un único grupo conocido. ``origen`` es ``ley`` si alguno lo
    fija una ley autonómica (Policía Local, bomberos).
    """
    plazas = [
        (clean_text(m.group(2)), p) for p in texto.split("\n\n") if (m := _CATEGORIA.match(p))
    ] or [(puesto, texto)]
    conocidos: list[str] = []
    evidencias: list[str] = []
    origen = "subescala"
    incompleto = False
    for nombre, plaza in plazas:
        encontrados = _grupo_de_plaza(nombre, plaza, comunidad)
        if not encontrados:
            incompleto = True
        for grupo, de_donde, evidencia in encontrados:
            if grupo not in conocidos:
                conocidos.append(grupo)
            if de_donde == "ley":
                origen = "ley"
            evidencias.append(evidencia)
    if not conocidos:
        return None
    return {
        "grupo": conocidos[0] if len(conocidos) == 1 and not incompleto else None,
        "grupos": conocidos,
        "incompleto": incompleto,
        "origen": origen,
        "evidencia": "; ".join(dict.fromkeys(evidencias))[:300],
    }


def _servicios(texto: str, puesto: str = "") -> list[str]:
    """Policía Local o bomberos, si alguna plaza lo es: el título puede decir solo "Cabo"."""
    plazas = [
        (clean_text(m.group(2)), p) for p in texto.split("\n\n") if (m := _CATEGORIA.match(p))
    ] or [(puesto, texto)]
    encontrados = [
        grupos.servicio(nombre, clase)
        for nombre, plaza in plazas
        for clase in ([m.group(3) for m in _SUBESCALA.finditer(plaza)] or [None])
    ]
    return list(dict.fromkeys(s for s in encontrados if s))


# «…de dos plazas de oficial tercera de oficios auxiliares, nivel 8, para personal laboral fijo».
_PLAZAS_LABORALES = re.compile(
    r"\bplazas?\b[^\n]{0,250}?\bpara personal laboral fijo (?:acogido|incluido|sujeto)", re.IGNORECASE
)


def solo_laboral(texto: str, titulo: str) -> bool:
    """Todas las plazas son de personal laboral: no tienen grupo A1-C2, que es de los
    funcionarios (EBEP, arts. 76 y 77); las clasifica su convenio."""
    plazas = [p for p in texto.split("\n\n") if _CATEGORIA.match(p)]
    if plazas:
        return all(_es_laboral(p) and not _SUBESCALA.search(p) for p in plazas)
    plano = norm(titulo)
    if _PLAZAS_LABORALES.search(texto) and not re.search(r"\b(funcionari|cuerpos?\b|escalas?\b)", plano):
        return True
    return _es_laboral(titulo) and "funcionari" not in plano


def es_convocatoria_nueva(item: dict[str, Any]) -> bool:
    titulo = item.get("titulo") or ""
    return bool(_NUEVA.search(titulo)) and not _NO_NUEVA.search(titulo)


def descarte_dudoso(item: dict[str, Any]) -> bool:
    """Descartado sin una razón explícita, pero con palabras de convocatoria: quizá una
    fórmula que ``_NUEVA`` aún no reconoce (así se perdieron dos de la Universidad de
    Zaragoza). No se incorpora; se avisa para revisarlo."""
    titulo = item.get("titulo") or ""
    return (
        not es_convocatoria_nueva(item)
        and not _NO_NUEVA.search(titulo)
        and not _EXCLUIDA.search(titulo)
        and not _SIN_ACCESO.search(titulo)
        and bool(_PARECE_CONVOCATORIA.search(titulo))
    )


# Porcentaje de fichas sin un dato a partir del cual el formato del BOE puede haber cambiado.
# En la auditoría de diciembre de 2026 era 0 en todos (116 fichas).
UMBRAL_CALIDAD = 0.10
MINIMO_FICHAS = 20
TTL_SIN_ANALISIS = 20 * 3600


def calidad(
    registros: list[dict[str, Any]], dudosos: list[dict[str, Any]]
) -> dict[str, Any]:
    """Cuántas fichas del BOE se quedaron sin cada dato y qué descartes conviene revisar.

    Un aumento brusco indica que el BOE ha cambiado de redacción y las reglas ya no la
    reconocen (los datos quedan vacíos, no se inventan)."""
    locales = [r for r in registros if r.get("ambito") == "LOCAL"]
    faltan = {
        "sin_plazas": sum(1 for r in registros if (r.get("plazas") or {}).get("convocadas") is None),
        "sin_plazo": sum(1 for r in registros if not r.get("plazos")),
        # Solo locales: en las estatales el organismo es el ministerio (sale del departamento).
        "locales_sin_organismo": sum(
            1 for r in locales
            if norm(r.get("organismo")) == norm((r.get("raw") or {}).get("departamento"))
        ),
        "locales_sin_provincia": sum(1 for r in locales if not r.get("provincia")),
    }
    return {
        "fichas": len(registros),
        **faltan,
        "descartes_dudosos": [
            {"boe_id": d.get("boe_id"), "titulo": (d.get("titulo") or "")[:200]}
            for d in dudosos
        ],
    }


def alertas(datos: dict[str, Any]) -> list[str]:
    """Avisos legibles a partir de ``calidad``."""
    textos = []
    total = datos.get("fichas") or 0
    if total >= MINIMO_FICHAS:
        nombres = {
            "sin_plazas": "sin plazas", "sin_plazo": "sin plazo",
            "locales_sin_organismo": "locales sin organismo",
            "locales_sin_provincia": "locales sin provincia",
        }
        for clave, nombre in nombres.items():
            if datos.get(clave, 0) / total > UMBRAL_CALIDAD:
                textos.append(
                    f"{datos[clave]} de {total} fichas del BOE {nombre}: puede que el BOE haya "
                    "cambiado de formato; revisa con `oposiciones estado`"
                )
    dudosos = datos.get("descartes_dudosos") or []
    if dudosos:
        ids = ", ".join(d["boe_id"] for d in dudosos[:3]) + ("…" if len(dudosos) > 3 else "")
        textos.append(
            f"{len(dudosos)} anuncios del BOE parecen convocatorias pero no se han incorporado "
            f"({ids}); `oposiciones estado` los lista"
        )
    return textos


# Universidades que dependen del Estado y no de una comunidad autónoma.
_UNIVERSIDADES_ESTATALES = (
    "universidad nacional de educacion a distancia",
    "universidad internacional menendez pelayo",
)


def _ambito(departamento: str, titulo: str = "") -> str:
    clave = norm(departamento)
    if "administracion local" in clave:
        return "LOCAL"
    if clave.startswith("ministerio") or "administracion general del estado" in clave:
        return "NACIONAL"
    if any(nombre in norm(titulo) for nombre in _UNIVERSIDADES_ESTATALES):
        return "NACIONAL"
    return "AUTONÓMICO"


# Tras una coma, una entidad dependiente ("…, Fiestas de Santa Cruz de Tenerife, EPEL, M.P."):
# el organismo es el principal. Sin estas marcas, la coma es parte del nombre del municipio.
_DEPENDIENTE = re.compile(
    r"\b(?:EPEL|E\.P\.E\.L\.|O\.A\.L?\.?|M\.P\.|S\.A\.|S\.L\.|Fundaci[oó]n|Empresa|"
    r"Sociedad|Entidad P[uú]blica|Patronato|Instituto|Organismo|Agencia|Servicio|Consorcio)",
    re.IGNORECASE,
)


# «de la Delegación Especial del Estado en el Consorcio de la Zona Franca de Vigo, por la que…»: el BOE
# lo publica bajo el ministerio, pero convoca el consorcio y las plazas son suyas.
_CONSORCIO_DEL_ESTADO = re.compile(
    r",\s+de la Delegaci[oó]n Especial del Estado en el (Consorcio [^,;.()]+?)(?=,\s+por la que\b)",
    re.IGNORECASE,
)


def _consorcio_del_estado(titulo: str) -> str | None:
    match = _CONSORCIO_DEL_ESTADO.search(titulo)
    return clean_text(match.group(1)) if match else None


def _organismo(titulo: str, departamento: str) -> str:
    if consorcio := _consorcio_del_estado(titulo):
        return consorcio
    match = _ORGANISMO.search(titulo)
    if match:
        nombre = clean_text(re.sub(r"\s*\([^)]*\)\s*$", "", match.group(1)))
        # El BOE antepone «Comarca» a las comarcas catalanas: «Comarca Consell Comarcal de les Garrigues».
        nombre = re.sub(r"^Comarca (?=Consell Comarcal\b)", "", nombre)
        principal, _, resto = nombre.partition(",")
        return clean_text(principal) if resto and _DEPENDIENTE.search(resto) else nombre
    return _capitalizar(departamento) if departamento.isupper() else departamento


def _comunidad_del_titulo(titulo: str) -> str | None:
    """Comunidad entre paréntesis cuando no hay provincia: "…de Benabarre y Tolva (Aragón)"."""
    antes = re.split(r",\s+referente|,\s+por la que", titulo, maxsplit=1)[0]
    for contenido in reversed(re.findall(r"\(([^()]+)\)", antes)):
        comunidad = geografia.comunidad_de_departamento(contenido)
        if comunidad:
            return comunidad
    return None


_MINUSCULAS = {"de", "del", "la", "las", "los", "y", "e", "el", "para", "a", "en"}


def _capitalizar(texto: str) -> str:
    """"MINISTERIO DE DEFENSA" -> "Ministerio de Defensa"."""
    palabras = texto.lower().split()
    return " ".join(
        p if (i and p in _MINUSCULAS) else p[:1].upper() + p[1:] for i, p in enumerate(palabras)
    )


def _provincia(titulo: str) -> str | None:
    """Provincia entre paréntesis antes de ", referente a…": "del Ayuntamiento de Utebo
    (Zaragoza)", también si sigue un organismo ("de Vic (Barcelona), Organismo Autónomo…")."""
    antes = re.split(r",\s+referente|,\s+por la que", titulo, maxsplit=1)[0]
    for contenido in reversed(re.findall(r"\(([^()]+)\)", antes)):
        provincia = geografia.provincia(contenido)
        if provincia:
            return provincia
    return None


def _provincia_de_organismo(organismo: str) -> str | None:
    """Provincia deducida del nombre del organismo: "Ayuntamiento de Palencia" -> PALENCIA,
    "Consorcio ... da Coruña" -> A CORUÑA. No se inventa: si el nombre no es una provincia,
    devuelve ``None``."""
    match = _ORGANISMO_PROVINCIA.search(organismo)
    if not match:
        return None
    # "de Las Palmas de Gran Canaria": el artículo es parte del nombre.
    con_articulo = re.search(r"\b(?:de|del)\s+((?:las|los|la)\s+.+)$", organismo, re.IGNORECASE)
    return geografia.provincia(match.group(1)) or (
        geografia.provincia(con_articulo.group(1)) if con_articulo else None
    )


# "En el «Boletín Oficial de la Provincia de Huesca» número 220…, se han publicado las bases".
_BOLETIN_PROVINCIA = re.compile(r"«Bolet[ií]n Oficial de la Provincia de ([^»]+)»", re.IGNORECASE)


def _provincia_del_boletin(texto: str) -> str | None:
    """Provincia del boletín donde una entidad local publica sus bases, si solo se cita uno."""
    provincias = {geografia.provincia(n) for n in _BOLETIN_PROVINCIA.findall(texto)}
    return provincias.pop() if len(provincias) == 1 else None


def _numero(palabra: str) -> int | None:
    from .pdf import _parse_number

    return _parse_number(palabra)


def _categorias(texto: str) -> list[tuple[int, str]]:
    """Plazas por categoría en los anuncios: "Dos plazas de Administrativo/a, …"."""
    encontradas: list[tuple[int, str]] = []
    for parrafo in texto.split("\n\n"):
        match = _CATEGORIA.match(parrafo)
        if not match:
            continue
        cuantas = _numero(match.group(1))
        nombre = clean_text(match.group(2)).rstrip(".")
        if cuantas is not None and nombre:
            encontradas.append((cuantas, nombre))
    return encontradas


def _recorta(nombre: str, maximo: int = 300) -> str:
    """Corta en un separador, no a mitad de palabra, y lo marca con puntos suspensivos."""
    nombre = clean_text(nombre).rstrip(".")
    if len(nombre) <= maximo:
        return nombre[:1].upper() + nombre[1:]
    corte = max(nombre.rfind(sep, 0, maximo - 1) for sep in (";", ",", " "))
    corto = nombre[: corte if corte > 0 else maximo - 1].rstrip(" ,;") + "…"
    return corto[:1].upper() + corto[1:]


def cuerpos_de_tablas(tablas: list[dict[str, Any]]) -> list[str]:
    """Cuerpos de la tabla "Cuerpo/Escala | Subgrupo | Anexo" de las convocatorias conjuntas."""
    nombres: list[str] = []
    for tabla in tablas:
        cabecera = [norm(c) for c in tabla.get("cabecera") or []]
        if not cabecera or not re.match(r"cuerpos?\b|escalas?\b", cabecera[0]):
            continue
        if not any("grupo" in c for c in cabecera[1:]):
            continue
        for fila in tabla.get("filas") or []:
            nombre = re.sub(r"\s*\([^)]*\)\.?$", "", fila[0]).strip(" .") if fila else ""
            if nombre and nombre not in nombres:
                nombres.append(nombre)
    return nombres


def _puesto_laboral(texto: str) -> str | None:
    """El puesto de una plaza que el título solo llama «personal laboral»."""
    for patron in (_PUESTO_EN_TEXTO, _PUESTO_TRAS_GRUPO):
        if concreto := patron.search(texto[:3000]):
            return concreto.group(1)
    return "; ".join(dict.fromkeys(_PUESTO_EN_ANEXO.findall(texto))) or None


def _especialidad_en_texto(cuerpo: str, texto: str) -> str | None:
    """«especialidad Electricidad», si el anuncio la dice justo detrás de la escala y es una sola."""
    patron = re.compile(
        re.escape(cuerpo) + r",\s+(especialidad\s+[^,.;\n]+?)(?=\s+de la Universidad\b|[,.;\n]|$)",
        re.IGNORECASE,
    )
    dichas = {clean_text(e) for e in patron.findall(texto[:3000])}
    if len(dichas) != 1:
        return None
    dicha = dichas.pop()
    return dicha[0].lower() + dicha[1:]


def _titulo(
    item: dict[str, Any], categorias: list[tuple[int, str]], texto: str = ""
) -> str:
    if categorias:
        nombres: list[str] = []
        for _, nombre in categorias:
            if nombre not in nombres:
                nombres.append(nombre)
        return _recorta("; ".join(nombres))
    titulo = item.get("titulo") or ""
    match = _CUERPO.search(titulo)
    if match:
        cuerpo, fin = match.group(1), match.end(1)
        if lista := _SIGUE_LISTA.match(titulo, fin):
            cuerpo, fin = cuerpo + lista.group(0), lista.end()
        detalle = _ESPECIALIDAD.search(titulo, fin)
        especialidad = detalle.group(1) if detalle else _especialidad_en_texto(cuerpo, texto)
        return _recorta(f"{cuerpo}, {especialidad}" if especialidad else cuerpo)
    for patron in _PUESTOS:
        match = patron.search(titulo)
        if not match:
            continue
        puesto = re.sub(r"(, | y )de (?=[A-ZÁÉÍÓÚÑ])", r"\1", match.group(1))
        if puesto.lower().startswith("personal laboral"):
            puesto = _puesto_laboral(texto) or puesto
        return _recorta(puesto)
    resto = re.split(r"por la que se convoca\w*\s+", titulo, maxsplit=1, flags=re.IGNORECASE)
    return _recorta(resto[-1])


_MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
    "octubre", "noviembre", "diciembre",
)
_FECHA = r"(\d{1,2}) de (" + "|".join(_MESES) + r")(?:,? (?:de )?(\d{4}))?"


def _fecha(dia: str, mes: str, anio: str | None, referencia: date) -> date | None:
    try:
        return date(int(anio) if anio else referencia.year, _MESES.index(mes.lower()) + 1,
                    int(dia))
    except ValueError:
        return None


# "El número de plazas convocadas es de 722", "se convocan 222 plazas": el total, por delante
# del primer "N plazas" suelto (que puede ser solo un cuerpo de la convocatoria).
_PLAZAS_TOTAL = re.compile(
    r"n[uú]mero (?:total )?de plazas convocadas es de ([\d.]+)"
    r"|se convocan (?:un total de )?([\d.]+) (?:plazas|puestos de trabajo)"
    # "convocar pruebas selectivas … para la cobertura de nueve plazas de …"
    r"|para la cobertura de ([\d.]+|[a-záéíóúüñ]+(?:\s+y\s+[a-záéíóúüñ]+)?) plazas\b"
    r"|selecci[oó]n de personal para cubrir ([\d.]+|[a-záéíóúüñ]+) puestos? vacantes?\b",
    re.IGNORECASE,
)
# Bases del Estado: "para cubrir 1.065 plazas de acceso libre, y 500 por promoción interna" y,
# después, "Del total de las plazas convocadas por el sistema de acceso libre se reservarán 144".
_LIBRE_E_INTERNA = re.compile(
    r"para cubrir ([\d.]+) plazas de acceso libre(?:,? y ([\d.]+) (?:plazas )?"
    r"(?:de|por) (?:el sistema de )?promoci[oó]n interna)?",
    re.IGNORECASE,
)
_RESERVA_LIBRE = re.compile(
    r"del total de las plazas convocadas por el sistema de acceso libre se reservar[aá]n ([\d.]+) "
    r"para ser cubiertas por personas con un grado de discapacidad", re.IGNORECASE,
)
_RESERVA_MILITAR = re.compile(r"tropa y mariner[ií]a|reserva militar", re.IGNORECASE)
# "del total de plazas convocadas, se reservarán 53 para los militares profesionales de tropa…".
_CUPO_MILITAR = re.compile(
    r"se reservar[aá]n? ([\d.]+) (?:plazas )?para los militares profesionales", re.IGNORECASE
)
# "quince plazas para el ingreso por el turno de acceso libre, trece plazas por el turno de…".
_PLAZAS_TURNO = re.compile(
    r"\b(\d{1,3}(?:\.\d{3})+|\d{1,4}|(?:[a-záéíóúüñ]+\s+){0,3}[a-záéíóúüñ]+)\s+plazas?\s+"
    r"(?:para el ingreso\s+)?por el turno\b",
    re.IGNORECASE,
)
# "El plazo de presentación de solicitudes es del 28 de octubre al 16 de noviembre de 2026"; "…es de
# diez días hábiles, que se inicia el día 7 de enero de 2027 y finaliza el día 20 de enero de 2027".
_PLAZO_FECHAS = re.compile(
    r"plazo (?:de|para la) presentaci[oó]n de (?:las )?(?:solicitudes|instancias)[^.]*?"
    rf"\b(?:del? (?:d[ií]a )?|(?:comprendido )?entre (?:los d[ií]as |el )?|"
    rf"(?:inicia|comienza|empieza)(?:r[aá])? el (?:d[ií]a )?){_FECHA},? "
    rf"(?:al|hasta el|y el|y|y (?:finaliza|termina|acaba)(?:r[aá])? el) (?:d[ií]a )?{_FECHA}",
    re.IGNORECASE,
)
_BOLETIN = re.compile(r"«([^»]+)»")
# Reapertura: "Se abre un nuevo plazo de presentación de instancias, exclusivamente para las
# plazas o puestos objeto de esta rectificación".
_REAPERTURA = re.compile(r"se abre un nuevo plazo de presentaci", re.IGNORECASE)
# Aviso de que se rectificaron las bases de una convocatoria ya anunciada, sin nuevo plazo: no es
# una convocatoria nueva.
_SOLO_RECTIFICACION = re.compile(r"se ha publicado (?:un )?anuncio de rectificaci", re.IGNORECASE)
# Grupos explícitos encadenados: "subgrupo A1 (Cuerpo de …) y A2 (Cuerpo de …)".
_GRUPO_CADENA = re.compile(
    r"(?:sub)?grupos?\s+(?:[ABC],?\s+(?:sub)?grupo\s+)?(A1|A2|C1|C2|B)\b"
    r"((?:\s*\([^)]*\))?(?:\s*(?:,|y|e)\s*(?:A1|A2|C1|C2|B)\b(?:\s*\([^)]*\))?)*)",
    re.IGNORECASE,
)


def _plazas_por_turno(texto: str) -> int | None:
    """Suma los tramos "quince plazas … por el turno libre, trece plazas por el turno de…".

    Hace falta que el anuncio dé al menos dos tramos: con uno solo no se sabe si es el total.
    """
    tramos = [
        _numero(m.group(1))
        for m in _PLAZAS_TURNO.finditer(texto)
    ]
    if len(tramos) < 2 or any(t is None for t in tramos):
        return None
    return sum(t for t in tramos if t is not None)


# "turno libre, de seis (6) plazas y por promoción interna, de cuatro (4) plazas".
_LIBRE_Y_LUEGO_INTERNA = re.compile(
    r"\bturno (?:de acceso )?libre, (?:de )?[a-záéíóúñ]+ \((\d{1,4})\) plazas?,? y (?:por|en) (?:el turno de )?"
    r"promoci[oó]n interna, (?:de )?[a-záéíóúñ]+ \((\d{1,4})\) plazas?\b",
    re.IGNORECASE,
)


# Turno de cada plaza: "…, en turno libre", "turno de movilidad", "turno reservado a personas
# con discapacidad". El orden importa: "promoción interna" puede ir con "turno libre" cerca.
_TURNO = re.compile(
    r"\bturno (?:de |reservado a |de reserva (?:por|para) )?(?:las )?"
    r"(?P<turno>(?:acceso )?libre|promoci[oó]n interna|movilidad|"
    r"(?:personas con )?discapacidad(?: intelectual)?)",
    re.IGNORECASE,
)
TURNOS = (
    "libres", "internas", "discapacidad_general", "discapacidad_intelectual", "movilidad",
    "reserva_militar",
)


def _clave_turno(texto: str) -> str:
    clave = norm(texto)
    if "libre" in clave:
        return "libres"
    if "interna" in clave:
        return "internas"
    if "movilidad" in clave:
        return "movilidad"
    return "discapacidad_intelectual" if "intelectual" in clave else "discapacidad_general"


def _turnos_de_parrafos(texto: str) -> dict[str, int] | None:
    """"Seis plazas de…, en turno libre." / "Una plaza de…, en turno reservado a personas con
    discapacidad.": un párrafo por turno. Si a alguno le falta el turno o tiene dos, ``None``."""
    turnos: dict[str, int] = {}
    for parrafo in texto.split("\n\n"):
        match = _CATEGORIA.match(parrafo)
        if not match:
            continue
        cuantas = _numero(match.group(1))
        claves = {_clave_turno(m.group("turno")) for m in _TURNO.finditer(parrafo)}
        if "internas" in claves:  # las reservadas dentro de la promoción interna van con ella
            claves = {"internas"}
        if cuantas is None or len(claves) != 1:
            return None
        clave = claves.pop()
        turnos[clave] = turnos.get(clave, 0) + cuantas
    return turnos or None


def _turnos_de_frase(texto: str) -> dict[str, int] | None:
    """"quince plazas para el ingreso por el turno de acceso libre, trece plazas por el turno de
    promoción interna…" (al menos dos tramos, como ``_plazas_por_turno``)."""
    turnos: dict[str, int] = {}
    tramos = list(_PLAZAS_TURNO.finditer(texto))
    if len(tramos) < 2:
        return None
    for tramo in tramos:
        cuantas = _numero(tramo.group(1))
        turno = _TURNO.match(texto, tramo.end() - len("turno"))
        if cuantas is None or turno is None:
            return None
        clave = _clave_turno(turno.group("turno"))
        turnos[clave] = turnos.get(clave, 0) + cuantas
    return turnos


def _turnos_de_bases(texto: str) -> dict[str, int] | None:
    """Reparto de las bases del Estado (``_LIBRE_E_INTERNA``). ``None`` si no dicen la reserva por
    discapacidad o si parte de las libres son para militares y no dicen cuántas (si lo dicen, las
    descuenta ``_sin_militares``)."""
    match, reserva = _LIBRE_E_INTERNA.search(texto), _RESERVA_LIBRE.search(texto)
    if not match or not reserva or (
        _RESERVA_MILITAR.search(texto) and not _CUPO_MILITAR.search(texto)
    ):
        return None
    libres, discapacidad = _entero(match.group(1)), _entero(reserva.group(1))
    if libres is None or discapacidad is None or discapacidad > libres:
        return None
    turnos = {"libres": libres - discapacidad, "discapacidad_general": discapacidad}
    if match.group(2):
        turnos["internas"] = _entero(match.group(2)) or 0
    return turnos


# "a) Turno de acceso libre: 31 puestos." / "– Plazas del contingente general por el turno de
# promoción interna: 22 plazas."
_LINEA_TURNO_PLAZAS = re.compile(
    r"^\s*(?:[a-z]\)|[–—-])\s*(?P<turno>(?:turno|plazas del contingente)\b[^:.;\n]{0,150}):\s*"
    r"(?P<n>[\d.]*\d) (?:plazas?|puestos?)\s*[.;]?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
# "b) Una (1) plaza para el turno de acceso para personas con discapacidad, …"
_LINEA_PLAZAS_TURNO = re.compile(
    r"^\s*(?:[a-z]\)|[–—-])\s*[a-záéíóúñ]+ \((?P<n>\d{1,4})\) plazas? para el turno de "
    r"(?P<turno>acceso libre|promoci[oó]n interna|"
    r"(?:acceso para )?personas con discapacidad(?: intelectual)?)",
    re.IGNORECASE | re.MULTILINE,
)
_COBERTURA_LIBRE = re.compile(
    r"proceso selectivo de acceso libre para la cobertura de ([\d.]*\d|[a-záéíóúñ]+) plazas",
    re.IGNORECASE,
)
_RESERVA_DEL_TOTAL = re.compile(
    r"del total de (?:las )?plazas convocadas, se reservan? ([\d.]*\d|[a-záéíóúñ]+) plazas? "
    r"para (?:su cobertura|ser cubiertas?) por personas con discapacidad( intelectual)?",
    re.IGNORECASE,
)


def _turnos_de_lista(texto: str) -> dict[str, int] | None:
    """Una línea por turno con sus plazas. ``None`` si de alguna no se sabe el turno."""
    turnos: dict[str, int] = {}
    lineas = [*_LINEA_TURNO_PLAZAS.finditer(texto)] or [*_LINEA_PLAZAS_TURNO.finditer(texto)]
    if len(lineas) < 2:
        return None
    for linea in lineas:
        turno, cuantas = norm(linea.group("turno")), _entero(linea.group("n"))
        if "interna" in turno:  # las reservadas dentro de la promoción interna van con ella
            clave = "internas"
        elif "discapacidad" in turno:
            clave = _clave_turno("discapacidad intelectual" if "intelectual" in turno else "")
        elif "libre" in turno:
            clave = "libres"
        else:
            return None
        if cuantas is None:
            return None
        turnos[clave] = turnos.get(clave, 0) + cuantas
    return turnos


def _turnos_de_reserva(texto: str) -> dict[str, int] | None:
    """"proceso selectivo de acceso libre para la cobertura de once plazas" y "del total de plazas
    convocadas, se reserva una plaza… por personas con discapacidad"."""
    total, reservas = _COBERTURA_LIBRE.search(texto), [*_RESERVA_DEL_TOTAL.finditer(texto)]
    if not total or len(reservas) != 1 or _RESERVA_MILITAR.search(texto):
        return None
    plazas, reservadas = _numero(total.group(1)), _numero(reservas[0].group(1))
    if plazas is None or reservadas is None or reservadas > plazas:
        return None
    clave = "discapacidad_intelectual" if reservas[0].group(2) else "discapacidad_general"
    return {"libres": plazas - reservadas, clave: reservadas}


def _sin_militares(turnos: dict[str, int], texto: str) -> dict[str, int]:
    """Hay tablas que cuentan la reserva militar como "acceso general" y solo el texto dice cuántas
    son: a esas no puede optar cualquiera. Vacío si las cuentas no cuadran."""
    cupo = _CUPO_MILITAR.search(texto)
    militares = _entero(cupo.group(1)) if cupo else None
    if not militares or turnos.get("reserva_militar"):
        return turnos
    libres = turnos.get("libres", 0)
    if militares > libres:
        return {}
    return {**turnos, "libres": libres - militares, "reserva_militar": militares}


def _fila_turno_libre(tablas: list[dict[str, Any]]) -> dict[str, int] | None:
    """Personal laboral del Estado: tabla con cabecera "Acceso general | Reserva de tropa… | Total
    turno libre", subcabecera "General | Reserva discapacidad | Cupo… | Cupo…" y fila "Total"."""
    for tabla in tablas:
        cabecera = [norm(c) for c in tabla.get("cabecera") or []]
        filas = tabla.get("filas") or []
        if "total turno libre" not in cabecera or not filas:
            continue
        if [norm(c)[:7] for c in filas[0]] != ["general", "reserva", "cupo ul", "cupo ge"]:
            continue
        fila: list[str] = next((f for f in filas if norm(f[0]) == "total"), [])
        numeros = [n for c in fila[1:] if (n := _entero(c)) is not None]
        if len(numeros) == 5 and sum(numeros[:4]) == numeros[4]:
            return {"libres": numeros[0], "discapacidad_general": numeros[1],
                    "reserva_militar": numeros[2] + numeros[3]}
    return None


_TABLA_PLAZAS = re.compile(r"n[uú]mero de plazas|plazas convocadas", re.IGNORECASE)
_TABLA_TURNO = re.compile(r"turno libre|promoci[oó]n interna", re.IGNORECASE)
# Tablas que repiten las mismas plazas desglosadas por año de oferta o por territorio.
_TABLA_DESGLOSE = re.compile(
    r"real(?:es)? decretos? de oferta|distribuci[oó]n territorial|por secci[oó]n|por provincia",
    re.IGNORECASE,
)


def _entero(valor: str) -> int | None:
    limpio = valor.replace(".", "").strip()
    return int(limpio) if limpio.isdigit() else None


def _tablas_de_plazas(
    tablas: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], list[str], list[list[str]]]] | None:
    """Tablas "Número de plazas convocadas" con columna "Total": (tabla, cabecera, filas que
    suman). Se descartan las que repiten las mismas plazas por año de oferta o por territorio.
    ``None`` si alguna no se entiende: mejor no dar total que darlo mal."""
    usadas = []
    for tabla in tablas:
        cabecera = [norm(c) for c in tabla.get("cabecera") or []]
        if "total" not in cabecera:
            continue
        contexto = f"{tabla.get('titulo') or ''} {tabla.get('contexto') or ''}"
        if _TABLA_DESGLOSE.search(contexto) or any("ano" in c.split() for c in cabecera):
            continue
        de_plazas = bool(_TABLA_PLAZAS.search(tabla.get("titulo") or "")) or (
            not tabla.get("titulo")
            and any(c in ("acceso general", "discapacidad", "turno libre", "promocion interna")
                    for c in cabecera)
        )
        if not de_plazas:
            continue
        col = cabecera.index("total")
        filas = [f for f in tabla.get("filas") or [] if len(f) > col]
        fila_total = next((f for f in filas if norm(f[0]).startswith("total")), None)
        sumandos = [fila_total] if fila_total else filas
        if not sumandos or any(_entero(f[col]) is None for f in sumandos):
            return None
        usadas.append((tabla, cabecera, sumandos))
    return usadas


def _filas_docentes(tablas: list[dict[str, Any]]) -> list[list[int]]:
    """Fila "Total." de las tablas de especialidades docentes: [libres, reservas…, total]. Solo
    si la cabecera (o la nota al pie) dice que son libres y de reserva y la suma cuadra."""
    totales = []
    for tabla in tablas:
        cabecera = [norm(c) for c in tabla.get("cabecera") or []]
        filas = tabla.get("filas") or []
        pie = norm(" ".join(" ".join(f) for f in filas[-1:]))
        if "especialidad" not in cabecera or not any("plazas" in c for c in cabecera):
            continue
        if not (
            ("libres" in cabecera and any("discapacidad" in c for c in cabecera))
            or ("a turno libre" in pie and "b turno de reserva por discapacidad" in pie)
        ):
            continue
        fila = next((f for f in filas if re.match(r"(?:n )?total\b", norm(f[0]))), None)
        numeros = [_entero(c) for c in fila[1:]] if fila else []
        limpios = [n for n in numeros if n is not None]
        if len(limpios) < 3 or len(limpios) != len(numeros) or sum(limpios[:-1]) != limpios[-1]:
            return []
        totales.append(limpios)
    return totales


# Columnas de las tablas del turno libre. "RM": reserva para militares de tropa y marinería.
_COLUMNA_TURNO = {
    "acceso general": "libres", "discapacidad": "discapacidad_general",
    "discapacidad general": "discapacidad_general",
    "discapacidad intelectual": "discapacidad_intelectual",
    "rm 10 anos": "reserva_militar", "rm resto": "reserva_militar",
}


def _turnos_de_tablas(tablas: list[dict[str, Any]]) -> dict[str, int] | None:
    """Plazas por turno de las tablas. Las de promoción interna van juntas en ``internas``
    (también las reservadas); las del turno libre, por columna."""
    turnos: dict[str, int] = {}

    def suma(clave: str, cuantas: int) -> None:
        turnos[clave] = turnos.get(clave, 0) + cuantas

    for libres, *reservas, _ in _filas_docentes(tablas):
        suma("libres", libres)
        suma("discapacidad_general", sum(reservas))
    if turnos:
        return turnos
    for tabla, cabecera, filas in _tablas_de_plazas(tablas) or []:
        marcas = _TABLA_TURNO.findall(f"{tabla.get('contexto') or ''} {tabla.get('titulo') or ''}")
        if not marcas:
            return None
        interna = "interna" in norm(marcas[-1])
        for fila in filas:
            total = _entero(fila[cabecera.index("total")]) or 0
            if interna:
                suma("internas", total)
                continue
            partes = [
                (_COLUMNA_TURNO[c], _entero(v) or 0)
                for c, v in zip(cabecera, fila, strict=False) if c in _COLUMNA_TURNO
            ]
            if sum(n for _, n in partes) != total:
                return None
            for clave, cuantas in partes:
                suma(clave, cuantas)
    return turnos or None


_POR_LIBRE = re.compile(r"sistema (?:general )?de acceso libre|turno libre", re.IGNORECASE)
_POR_INTERNA = re.compile(r"promoci[oó]n interna", re.IGNORECASE)


def _via(titulo: str, turnos: dict[str, int]) -> str:
    """Vía de acceso que dice el título, o la única que hay en el desglose."""
    libre, interna = bool(_POR_LIBRE.search(titulo)), bool(_POR_INTERNA.search(titulo))
    if not (libre or interna) and turnos:
        interna = bool(turnos.get("internas"))
        libre = any(n for t, n in turnos.items() if t not in ("internas", "movilidad"))
    if libre and interna:
        return "Acceso libre y promoción interna"
    return "Acceso libre" if libre else "Promoción interna" if interna else ""


def plazas_por_turno(
    texto: str, tablas: list[dict[str, Any]], titulo: str, total: int | None
) -> dict[str, int]:
    """Cuántas plazas hay de cada turno, solo si el anuncio lo dice de todas y la suma es el
    total. Vacío si no: no se reparte a ojo."""
    if not total:
        return {}
    if re.search(r"para personas con discapacidad intelectual\.?$", titulo, re.IGNORECASE):
        return {"discapacidad_intelectual": total}
    for turnos in (
        _turnos_de_tablas(tablas), _fila_turno_libre(tablas), _turnos_de_parrafos(texto),
        _turnos_de_frase(texto), _turnos_de_bases(texto), _turnos_de_lista(texto),
        _turnos_de_reserva(texto), _turnos_libre_e_interna(texto),
    ):
        if turnos and sum(turnos.values()) == total:
            return {t: n for t, n in _sin_militares(turnos, texto).items() if n}
    if _POR_INTERNA.search(titulo) and not _POR_LIBRE.search(titulo):
        return {"internas": total}
    return {}


def plazas_de_tablas(tablas: list[dict[str, Any]]) -> int | None:
    """Total de plazas de las tablas "Número de plazas convocadas" (columna "Total").

    Las resoluciones con varios cuerpos dan las plazas solo en tablas, una por cuerpo y turno.
    Se suman las que hablan de plazas y tienen columna "Total"; se descartan las que repiten
    las mismas plazas por año de oferta o por territorio. ``None`` si no hay ninguna.
    """
    docentes = _filas_docentes(tablas)
    if docentes:
        return sum(fila[-1] for fila in docentes)
    laborales = _fila_turno_libre(tablas)
    if laborales:
        return sum(laborales.values())
    usadas = _tablas_de_plazas(tablas)
    if not usadas:
        return None
    return sum(
        _entero(fila[cabecera.index("total")]) or 0
        for _, cabecera, filas in usadas for fila in filas
    )


def _turnos_libre_e_interna(texto: str) -> dict[str, int] | None:
    match = _LIBRE_Y_LUEGO_INTERNA.search(texto)
    return {"libres": int(match.group(1)), "internas": int(match.group(2))} if match else None


def _total_plazas(texto: str) -> int | None:
    dos_turnos = _turnos_libre_e_interna(texto)
    if dos_turnos:
        return sum(dos_turnos.values())
    mixta = _LIBRE_E_INTERNA.search(texto)
    if mixta and mixta.group(2):
        return (_entero(mixta.group(1)) or 0) + (_entero(mixta.group(2)) or 0)
    match = _PLAZAS_TOTAL.search(texto)
    if not match:
        return _plazas_por_turno(texto)
    valor = next(g for g in match.groups() if g).replace(".", "")
    return int(valor) if valor.isdigit() else _numero(valor)


def _plazo_por_fechas(texto: str, publicado: date) -> tuple[date, date, str] | None:
    """Plazo con fechas de inicio y fin escritas en el anuncio (convocatorias docentes)."""
    match = _PLAZO_FECHAS.search(texto)
    if not match:
        return None
    fin = _fecha(match.group(4), match.group(5), match.group(6), publicado)
    if fin is None:
        return None
    inicio = _fecha(match.group(1), match.group(2), match.group(3) or str(fin.year), publicado)
    if inicio is None or inicio > fin:
        return None
    return inicio, fin, clean_text(match.group(0))


def _inicio_del_plazo(texto: str, evidencia: str, publicado: date) -> tuple[date | None, str]:
    """Desde qué publicación cuenta un plazo en días o meses.

    "…desde el siguiente al de la publicación de esta resolución en el «Boletín Oficial del
    Estado»" -> la fecha del BOE. Si cuenta desde otro boletín ("…en el «Boletín Oficial de la
    Provincia de Lleida»"), su fecha, si el anuncio la da («…» número 199, de 19 de octubre de
    2026; «…» de fecha 23 de noviembre). Si no la da, ``None``: no se estima un cierre.
    "La última publicación" en varios boletines se cuenta desde el BOE, que suele ser la última.
    Devuelve la fecha y de dónde sale ("BOE" o el nombre del boletín).
    """
    clave = norm(evidencia)
    if "ultima publicacion" in clave or "boletin oficial del estado" in clave:
        return publicado, "BOE"
    boletin = next(
        (b for b in _BOLETIN.findall(evidencia) if "estado" not in norm(b)), None
    )
    if boletin is None:
        return publicado, "BOE"
    cita = re.compile(
        rf"«{re.escape(boletin)}»(?:\s+(?:número|núm\.|n\.º)\s*\d+)?,?\s+de\s+"
        rf"(?:fecha\s+)?{_FECHA}",
        re.IGNORECASE,
    )
    match = cita.search(texto)
    if match:
        fecha = _fecha(match.group(1), match.group(2), match.group(3), publicado)
        if fecha is not None:
            return fecha, boletin
    return None, boletin


def _grupos_del_anuncio(extraido: dict[str, Any]) -> list[str]:
    """Grupos que el anuncio dice explícitamente. Solo con contexto ("subgrupo A1"): un
    código suelto o un grupo deducido de la titulación no valen para una ficha del BOE (en un
    anuncio de Navarra la "titulación" detectada era la frase del boletín). Si la frase
    encadena varios ("subgrupo A1 (…) y A2 (…)"), se devuelven todos."""
    dato = extraido.get("grupo") or {}
    if not dato.get("valor") or float(dato.get("confianza") or 0) < 0.85:
        return []
    grupos = [str(dato["valor"])]
    for match in _GRUPO_CADENA.finditer(str(dato.get("evidencia") or "")):
        for codigo in [match.group(1), *re.findall(r"A1|A2|C1|C2|B", match.group(2) or "")]:
            if codigo.upper() not in grupos:
                grupos.append(codigo.upper())
    return grupos


# Promoción interna: "De los cuerpos o escalas de la Administración General del Estado del
# subgrupo A2". Es el grupo de quien se presenta, no el de la plaza, que es el inmediato superior
# (EBEP, art. 18 y RD 364/1995, art. 73). Desde C1 (y B) se asciende a A2.
_ORIGEN_PROMOCION = re.compile(
    r"cuerpos o escalas de la Administraci[oó]n General del Estado del? "
    r"(?:grupo B (?:y|o) del )?subgrupo (A2|C1|C2)\b(?! (?:y|o) )",
    re.IGNORECASE,
)
_ASCENSO = {"C2": "C1", "C1": "A2", "A2": "A1"}
_PROMOCION_HORIZONTAL = re.compile(r"promoci[oó]n (?:interna )?horizontal", re.IGNORECASE)


def grupo_por_promocion(texto: str) -> tuple[str, str] | None:
    """Grupo de la plaza deducido del que se exige para promocionar: (grupo, evidencia)."""
    if _PROMOCION_HORIZONTAL.search(texto):
        return None
    origenes = {m.group(1).upper(): m.group(0) for m in _ORIGEN_PROMOCION.finditer(texto)}
    if len(origenes) != 1:
        return None
    origen, evidencia = origenes.popitem()
    return _ASCENSO[origen], clean_text(evidencia)


_CODIGO_GRUPO = re.compile(r"^(A1|A2|B|C1|C2)$")


def grupos_de_tablas(tablas: list[dict[str, Any]]) -> list[str]:
    """Grupos de las columnas "Subgrupo"/"Grupo" de las tablas del anuncio (resoluciones con
    varios cuerpos: "Cuerpo/Escala | Subgrupo | Anexo"). Solo celdas que son un código."""
    grupos: list[str] = []
    for tabla in tablas:
        cabecera = [norm(c) for c in tabla.get("cabecera") or []]
        for col, nombre in enumerate(cabecera):
            if nombre not in ("subgrupo", "grupo", "subgrupo de titulacion", "grupo/subgrupo"):
                continue
            for fila in tabla.get("filas") or []:
                if len(fila) > col:
                    codigo = fila[col].strip().upper()
                    if _CODIGO_GRUPO.match(codigo) and codigo not in grupos:
                        grupos.append(codigo)
    return grupos


def _plazos(
    texto: str, extraido: dict[str, Any], publicado: date, boe_id: str
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, str | None]:
    """Plazo del anuncio: (plazos, datos del plazo, desde dónde cuenta)."""
    plazos: list[dict[str, Any]] = []
    plazo = extraido.get("plazo") or {}
    plazo_raw: dict[str, Any] | None = None
    plazo_desde: str | None = None
    fin: date | None = None
    por_fechas = _plazo_por_fechas(texto, publicado)
    if por_fechas:
        # Fechas escritas en el anuncio: no es una estimación.
        inicio_fechas, fin_fechas, evidencia_fechas = por_fechas
        plazo_raw = {"inicio": inicio_fechas.isoformat(), "fin": fin_fechas.isoformat()}
        plazo_desde = "fechas"
        plazos.append({
            "plazo_id": f"{boe_id}-plazo",
            "inicio": inicio_fechas.isoformat(),
            "fin": fin_fechas.isoformat(),
            "mas_informacion": evidencia_fechas[:500],
        })
    elif plazo.get("dias") and plazo.get("tipo") in ("hábiles", "naturales") or plazo.get("meses"):
        base, origen = _inicio_del_plazo(texto, str(plazo.get("evidencia") or ""), publicado)
        plazo_desde = "BOE" if origen == "BOE" else (base.isoformat() if base else None)
        donde = "en el BOE" if origen == "BOE" else f"en el «{origen}»"
        if plazo.get("meses"):
            meses = int(plazo["meses"])
            plazo_raw = {"meses": meses}
            cuanto = f"{meses} {'mes' if meses == 1 else 'meses'}, de fecha a fecha, desde"
            fin = cierre_estimado_meses(base, meses) if base else None
        else:
            plazo_raw = {"dias": int(plazo["dias"]), "tipo": plazo["tipo"]}
            cuanto = f"{plazo['dias']} días {plazo['tipo']} desde el día siguiente"
            fin = cierre_estimado(base, int(plazo["dias"]), plazo["tipo"]) if base else None
        if fin is not None and base is not None:
            plazos.append({
                "plazo_id": PLAZO_ESTIMADO,
                "inicio": (base + timedelta(days=1)).isoformat(),
                "fin": fin.isoformat(),
                "mas_informacion": f"Estimado: {cuanto} a la publicación {donde} (no descuenta "
                                   f"festivos autonómicos ni locales; si el último día es "
                                   f"inhábil, la ley lo prorroga al siguiente hábil). "
                                   f"{plazo.get('evidencia', '')}"[:500],
            })
    return plazos, plazo_raw, plazo_desde


def _plazas(total: int | None, turnos: dict[str, int]) -> dict[str, Any]:
    """Con desglose, los turnos sin plazas son 0; sin él, ``None`` (no se sabe)."""
    return {"convocadas": total} | {
        t: turnos.get(t, 0) if turnos else None
        for t in ("libres", "internas", "discapacidad_general", "discapacidad_intelectual")
    }


def registro(item: dict[str, Any], documento: dict[str, Any], publicado: date) -> dict[str, Any]:
    """Ficha con la forma de las del PAG a partir de un anuncio del BOE y su texto."""
    texto = documento.get("texto") or ""
    extraido = analyze_text(texto)["extraido"]
    titulo_boe = item.get("titulo") or documento.get("titulo") or ""
    departamento = item.get("departamento") or documento.get("organismo") or ""
    ambito = _ambito(departamento, titulo_boe)
    categorias = _categorias(texto)
    organismo = _organismo(titulo_boe, departamento)

    provincia = None
    if ambito == "LOCAL":
        provincia = (
            _provincia(titulo_boe) or _provincia_de_organismo(organismo)
            or _provincia_del_boletin(texto)
        )
    elif _consorcio_del_estado(titulo_boe):
        # Sigue siendo estatal, pero las plazas están en un sitio.
        provincia = (
            _provincia_de_organismo(organismo) or geografia.provincia_de_consorcio(organismo)
        )
    comunidad = (
        geografia.comunidad_de(provincia) if provincia
        else geografia.comunidad_de_departamento(departamento)
    )
    if not comunidad and ambito == "LOCAL":
        comunidad = _comunidad_del_titulo(titulo_boe)
    if not comunidad and ambito == "AUTONÓMICO":
        # Universidades: "Universidad de Granada" -> Andalucía; "Universidad Jaume I", de una lista.
        sede = _provincia_de_organismo(organismo)
        comunidad = (
            geografia.comunidad_de(sede) if sede else geografia.comunidad_de_universidad(organismo)
        )

    plazas = (
        plazas_de_tablas(documento.get("tablas") or [])
        or _total_plazas(texto)
        or (sum(n for n, _ in categorias) if categorias else None)
        or (extraido.get("plazas") or {}).get("valor")
    )
    plazos, plazo_raw, plazo_desde = _plazos(texto, extraido, publicado, item["boe_id"])
    del_anuncio = _grupos_del_anuncio(extraido)
    if ambito == "NACIONAL" and del_anuncio:
        # La tasa depende por ley del grupo de la plaza. Si no coincide en nada con el del texto, la
        # frase hablaba de otro (quien promociona, los méritos, el tribunal): no vale.
        segun_tasa = grupos.por_tasa(texto)
        if segun_tasa and not set(segun_tasa) & set(del_anuncio):
            del_anuncio = []
    # Los grupos de una tabla "Subgrupo" completan (o corrigen) el del texto: una resolución
    # con varios cuerpos nombra en el texto solo uno ("subgrupo C2") y el resto va en la tabla.
    for codigo in grupos_de_tablas(documento.get("tablas") or []):
        if codigo not in del_anuncio:
            del_anuncio.append(codigo)
    grupo: str | None = None
    grupo_texto = ""
    raw_grupo: dict[str, Any] = {}
    promocion = grupo_por_promocion(texto) if not del_anuncio else None
    if promocion:
        grupo = promocion[0]
        raw_grupo = {
            "grupo_origen": "promocion", "grupos": [grupo], "grupo_evidencia": promocion[1],
        }
        grupo_texto = f"Deducido de la promoción interna: {promocion[1]}"[:300]
    elif del_anuncio:
        # La tasa completa los grupos ("para el subgrupo A2… y para el C2…") y los confirma.
        de_tasa = grupos.por_tasa(texto) if ambito == "NACIONAL" else []
        if set(de_tasa) >= set(del_anuncio):
            confirmado = {"grupo_confirmado": True}
            del_anuncio += [g for g in de_tasa if g not in del_anuncio]
        else:
            confirmado = {}
        grupo = del_anuncio[0] if len(del_anuncio) == 1 else None
        raw_grupo = {"grupo_origen": "anuncio", "grupos": del_anuncio, **confirmado}
        grupo_texto = ", ".join(del_anuncio)
    else:
        deducido = grupo_por_subescala(texto, comunidad, _titulo(item, categorias, texto))
        norma = grupos.por_norma(
            _titulo({"titulo": titulo_boe}, categorias, texto), f"{titulo_boe} {texto}"
        )
        if not deducido and norma:
            deducido = {"grupo": norma[0], "grupos": [norma[0]], "incompleto": False,
                        "origen": "ley", "evidencia": norma[1]}
        laboral = solo_laboral(texto, titulo_boe)
        de_tasa = (
            grupos.por_tasa(texto, "promoción interna" in titulo_boe.lower())
            if ambito == "NACIONAL" and not deducido and not laboral else []
        )
        if laboral:
            raw_grupo = {"laboral": True}
            grupo_texto = "Personal laboral: sin grupo de funcionario; lo clasifica su convenio"
        elif de_tasa:
            grupo = de_tasa[0] if len(de_tasa) == 1 else None
            raw_grupo = {"grupo_origen": "tasa", "grupos": de_tasa}
            grupo_texto = f"Deducido de la tasa de examen: {', '.join(de_tasa)}"
        elif deducido:
            grupo = deducido["grupo"]
            raw_grupo = {
                "grupo_origen": deducido["origen"],
                "grupos": deducido["grupos"],
                "grupo_evidencia": deducido["evidencia"],
            }
            if deducido["incompleto"]:
                raw_grupo["grupo_incompleto"] = True
            grupo_texto = _texto_deducido(deducido)
    titulacion = (extraido.get("titulacion") or {}).get("valor")
    boe_id = item["boe_id"]
    turnos = plazas_por_turno(texto, documento.get("tablas") or [], titulo_boe, plazas)
    data: dict[str, Any] = {
        "referencia": boe_id,
        "titulo": _titulo(item, categorias, texto),
        "descripcion": titulo_boe,
        "organismo": organismo,
        "ambito": ambito,
        "comunidad": comunidad or "",
        "provincia": provincia or "",
        "grupo": grupo_texto or grupo or "",
        "grupo_codigo": grupo,
        "nivel_titulacion": None,
        "cuerpo": "; ".join(cuerpos_de_tablas(documento.get("tablas") or [])),
        "seleccion": "",
        "via": _via(titulo_boe, turnos),
        "viagrupo": "",
        "tipo": "CONVOCATORIA",
        "plazas": _plazas(plazas, turnos),
        "plazos": plazos,
        "fecha_publicacion": publicado.isoformat(),
        "fecha_disposicion": documento.get("fecha_disposicion"),
        "diario": "BOE",
        "boe_id": boe_id,
        "requisitos": "",
        "observaciones": (
            "Reapertura del plazo por una rectificación de las bases: solo para las plazas "
            "rectificadas. La convocatoria se publicó antes en el BOE."
            if _REAPERTURA.search(texto) else ""
        ),
        "titulacion": titulacion or "",
        "unidad": "",
        "codigogrupo": "",
        "disposiciones": [],
        "enlaces": {
            "pdf": item.get("url_pdf") or documento.get("url_pdf") or "",
            "info": item.get("url_html") or documento.get("url_html") or "",
            "pruebas": "",
            "web": "",
        },
        "raw": {"fuente": "BOE", "epigrafe": item.get("epigrafe"), "departamento": departamento,
                "plazo": plazo_raw, "plazo_desde": plazo_desde,
                # Sin fecha de cierre: lo que dice el anuncio, para no dejarla sin explicar.
                "plazo_texto": None if plazos else (
                    clean_text(str((extraido.get("plazo") or {}).get("evidencia") or ""))[:400]
                    or None
                ),
                # Turnos que el PAG no distingue.
                "turnos": {t: turnos[t] for t in ("movilidad", "reserva_militar") if t in turnos},
                "servicios": _servicios(texto, _titulo(item, categorias, texto)),
                "reapertura": bool(_REAPERTURA.search(texto)), **raw_grupo},
    }
    data["search_text"] = search_text(data)
    return data


def _nota_correccion(
    correccion: dict[str, Any], plazo: bool, dudosa: bool, completa: bool = False
) -> str:
    fecha = "/".join(reversed((correccion["fecha"] or "").split("-")))
    nota = f"El BOE publicó una corrección el {fecha} ({correccion['boe_id']})"
    if dudosa:
        return f"{nota}, pero no está claro a qué anuncio se refiere: compruébalo."
    cambios = corr.cambios(correccion)
    if cambios:
        nota += " que cambia " + "; ".join(f"«{antes}» por «{ahora}»" for antes, ahora in cambios)
    if plazo:
        detalle = clean_text(correccion["nuevo_plazo"])
        nota += f"{' y' if cambios else ' que'} abre un nuevo plazo: «{detalle[:300]}»"
        if completa:
            nota += " Afecta a la convocatoria entera, así que vale para todas sus plazas."
        return nota if nota.endswith((".", "»")) else f"{nota}."
    if correccion["amplia"]:
        return f"{nota} que amplía el plazo; la fecha nueva hay que mirarla en esa corrección."
    return f"{nota}."


def anotar(
    registro_: dict[str, Any], correcciones: list[dict[str, Any]], *, sustituir: bool = False
) -> dict[str, Any]:
    """Añade a una ficha los plazos que abren sus correcciones, un aviso y el enlace a cada una.

    El BOE reabre el plazo «exclusivamente para las plazas objeto de esta corrección». Con
    ``sustituir`` (la corrección afecta a toda la convocatoria) el plazo nuevo reemplaza al
    antiguo; si no, se añade y el antiguo sigue valiendo para el resto de plazas.
    """
    notas = [registro_["observaciones"]] if registro_.get("observaciones") else []
    disposiciones = list(registro_.get("disposiciones") or [])
    for correccion in correcciones:
        plazos: list[dict[str, Any]] = []
        publicada = parse_date(correccion["fecha"])
        if correccion["nuevo_plazo"] and not correccion["dudosa"] and publicada:
            texto = correccion["nuevo_plazo"]
            plazos, _, _ = _plazos(
                texto, analyze_text(texto)["extraido"], publicada, correccion["boe_id"]
            )
        if plazos:
            registro_["raw"]["plazo_reabierto"] = True
            nuevo = plazos[0]
            previos = registro_.get("plazos") or []
            if sustituir:
                registro_["plazos"] = [nuevo]
            elif all((p.get("fin") or "") < nuevo["fin"] for p in previos):
                registro_["plazos"] = [*previos, nuevo]
        notas.append(_nota_correccion(correccion, bool(plazos), correccion["dudosa"], sustituir))
        disposiciones.append({
            "id": correccion["boe_id"],
            "descripcion": correccion["titulo"],
            "fuente": "BOE",
            "fecha_disposicion": None,
            "fecha_publicacion": correccion["fecha"],
            "mas_informacion": correccion["url"],
        })
    registro_["observaciones"] = " ".join(notas)
    registro_["disposiciones"] = disposiciones
    registro_["search_text"] = search_text(registro_)
    return registro_


def registro_corregido(
    item: dict[str, Any],
    documento: dict[str, Any],
    publicado: date,
    correcciones: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """``registro`` con las correcciones que el BOE publicó después (``correcciones.interpretar``)."""
    if not correcciones:
        return registro(item, documento, publicado)
    correcciones = sorted(correcciones, key=lambda c: c["fecha"] or "")
    titulo = item.get("titulo") or documento.get("titulo") or ""
    texto = documento.get("texto") or ""
    titulo_nuevo = corr.corregir(titulo, correcciones)
    nuevo = registro(
        {**item, "titulo": titulo_nuevo},
        {**documento, "titulo": titulo_nuevo, "texto": corr.corregir(texto, correcciones)},
        publicado,
    )
    nuevo["raw"]["sustituciones"] = [
        s for c in correcciones if not c["dudosa"] for s in c["sustituciones"]
    ]
    # Afecta a todo si cambia el título (otro ayuntamiento) o si solo hay un puesto.
    completa = titulo_nuevo != titulo or len(_categorias(texto)) == 1
    return anotar(nuevo, correcciones, sustituir=completa)


def completar_reapertura(
    registro_: dict[str, Any], documento: dict[str, Any], fetcher: Fetcher
) -> None:
    """Las reaperturas ("se abre un nuevo plazo… para las plazas objeto de esta rectificación") no
    dicen de qué puestos son: se leen en la convocatoria original que citan. Si la cita es de
    otro organismo (el BOE a veces la copia mal) o no se puede leer, la ficha se queda igual."""
    if not registro_["raw"].get("reapertura") or _categorias(documento.get("texto") or ""):
        return
    citada = boe.extract_boe_id(documento.get("texto"))
    if not citada or citada == registro_["boe_id"]:
        return
    try:
        original = boe.fetch_document(fetcher, citada)
    except Exception:  # noqa: BLE001 - es un añadido: nunca debe costar la ficha
        return
    organismo = _organismo(original.get("titulo") or "", original.get("organismo") or "")
    categorias = _categorias(original.get("texto") or "")
    if not categorias or norm(organismo) != norm(registro_["organismo"]):
        return
    puestos = _titulo({}, categorias)
    registro_["raw"]["servicios"] = (
        _servicios(original.get("texto") or "") or registro_["raw"].get("servicios") or []
    )
    if len(categorias) == 1:
        registro_["titulo"] = puestos
        total = registro_["plazas"].get("convocadas")
        turnos = _turnos_de_parrafos(original.get("texto") or "") or {}
        if total and sum(turnos.values()) == total:
            registro_["plazas"] = _plazas(total, turnos)
            registro_["via"] = registro_["via"] or _via("", turnos)
            registro_["raw"]["turnos"] = {
                t: turnos[t] for t in ("movilidad", "reserva_militar") if t in turnos
            }
        if solo_laboral(original.get("texto") or "", ""):
            registro_["raw"]["laboral"] = True
        deducido = grupo_por_subescala(original.get("texto") or "", registro_["comunidad"] or None)
        if not registro_["grupo_codigo"] and deducido and deducido["grupo"]:
            registro_["grupo_codigo"] = deducido["grupo"]
            registro_["grupo"] = (
                f"{_DEDUCIDO[deducido['origen']]}: {deducido['evidencia']}"
            )[:300]
            registro_["raw"].update(
                grupo_origen=deducido["origen"], grupos=deducido["grupos"],
                grupo_evidencia=deducido["evidencia"],
            )
    else:
        # No se sabe cuáles se rectificaron.
        if solo_laboral(original.get("texto") or "", ""):
            registro_["raw"]["laboral"] = True
        registro_["titulo"] = _recorta(f"Reapertura para algunas de estas plazas: {puestos}")
        # Los grupos posibles son los de la original. Si todas son del mismo, es ese.
        deducido = grupo_por_subescala(original.get("texto") or "", registro_["comunidad"] or None)
        if not registro_["grupo_codigo"] and not registro_["raw"].get("grupos") and deducido:
            registro_["grupo_codigo"] = deducido["grupo"]
            registro_["grupo"] = _texto_deducido(deducido)
            registro_["raw"].update(
                grupo_origen=deducido["origen"], grupos=deducido["grupos"],
                grupo_evidencia=deducido["evidencia"],
            )
            if deducido["incompleto"]:
                registro_["raw"]["grupo_incompleto"] = True
    registro_["search_text"] = search_text(registro_)


def leer_correccion(fetcher: Fetcher, boe_id: str, publicado: date) -> dict[str, Any]:
    """Lee una corrección. Si aún no se sabe qué anuncio corrige (el texto no lo cita y el BOE no
    había publicado su análisis cuando se guardó), se vuelve a pedir como mucho una vez al día."""
    correccion = corr.interpretar(boe.fetch_document(fetcher, boe_id), publicado)
    if not correccion["originales"]:
        correccion = corr.interpretar(
            boe.fetch_document(fetcher, boe_id, ttl=TTL_SIN_ANALISIS), publicado
        )
    return correccion


def _corta_el_recorrido(error: OposicionesError) -> bool:
    """Un formato roto o un bloqueo no se arreglan probando otro día; un 5xx sí."""
    return isinstance(error, (ApiChangedError, BlockedError, OfflineError))


def sincronizar(
    fetcher: Fetcher,
    desde: date,
    hasta: date,
    conocidos: set[str],
    progreso: Callable[[int, int], None] | None = None,
    dudosos: list[dict[str, Any]] | None = None,
    progreso_dias: Callable[[int, int], None] | None = None,
    correcciones: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Convocatorias nuevas del BOE entre dos fechas que no están en ``conocidos`` (ids del
    BOE que ya tiene el PAG). Un día que falla no impide leer los demás; si el formato
    cambió o la fuente bloquea, se corta y se devuelve lo obtenido con un aviso.

    Si se pasa ``dudosos``, se añaden ahí los anuncios descartados que parecen convocatorias
    (``descarte_dudoso``). ``progreso_dias(n, total)`` y ``progreso(n, total)`` informan de
    los sumarios leídos y de los anuncios (para la barra de progreso).

    Las correcciones publicadas en esos días se aplican a sus convocatorias y se añaden a
    ``correcciones`` (id del anuncio corregido -> correcciones), para aplicarlas también a las del
    PAG. Si reabren el plazo de una convocatoria anterior a ``desde``, esta se recupera."""
    correcciones = {} if correcciones is None else correcciones
    por_leer: list[tuple[str, date]] = []
    pendientes: list[tuple[dict[str, Any], date]] = []
    avisos: list[str] = []
    vistos = set(conocidos)
    dias = [desde + timedelta(days=n) for n in range((hasta - desde).days + 1)]
    total_dias = sum(1 for d in dias if d.weekday() != 6)
    leidos = 0
    dia = desde
    while dia <= hasta:
        if dia.weekday() != 6:
            leidos += 1
            if progreso_dias:
                progreso_dias(leidos, total_dias)
            try:
                fetched = boe.fetch_sumario(fetcher, dia)
                sumario = None
                if fetched is not None:
                    sumario = fetched.parsed or boe.parse_sumario(fetched.body)
                items = boe.items(sumario) if sumario is not None else []
            except OposicionesError as error:
                avisos.append(f"no se pudo leer el BOE del {dia.isoformat()} ({error.message})")
                if _corta_el_recorrido(error):
                    break
                items = []
            for item in items:
                boe_id = item.get("boe_id")
                if boe_id and boe_id not in vistos and es_convocatoria_nueva(item):
                    pendientes.append((item, dia))
                    vistos.add(boe_id)
                elif boe_id and corr.es_correccion(item):
                    por_leer.append((boe_id, dia))
                elif dudosos is not None and boe_id not in vistos and descarte_dudoso(item):
                    dudosos.append(item)
        dia += timedelta(days=1)

    for boe_id, publicada in por_leer:
        try:
            correccion = leer_correccion(fetcher, boe_id, publicada)
        except OposicionesError as error:
            avisos.append(f"no se pudo leer la corrección {boe_id} ({error.message})")
            continue
        for original in correccion["originales"]:
            correcciones.setdefault(original, []).append(correccion)
            if original not in vistos and correccion["nuevo_plazo"] and not correccion["dudosa"]:
                # Convocatoria anterior a los días leídos que vuelve a admitir solicitudes.
                pendientes.append(({"boe_id": original}, publicada))
                vistos.add(original)

    registros: list[dict[str, Any]] = []
    for n, (item, publicado) in enumerate(pendientes, start=1):
        suyas = correcciones.get(item["boe_id"], [])
        if corr.anulada(suyas):
            continue
        if progreso:
            progreso(n, len(pendientes))
        try:
            documento = boe.fetch_document(fetcher, item["boe_id"])
        except OposicionesError as error:
            avisos.append(f"no se pudo leer {item['boe_id']} ({error.message})")
            continue
        texto = documento.get("texto") or ""
        if _SOLO_RECTIFICACION.search(texto) and not _REAPERTURA.search(texto):
            continue
        if not item.get("titulo"):  # recuperada por una corrección: su propia fecha
            publicado = parse_date(documento.get("fecha_publicacion")) or publicado
        try:
            nuevo = registro_corregido(item, documento, publicado, suyas)
            registros.append(nuevo)
        except Exception as error:  # noqa: BLE001 - un anuncio raro no debe tumbar el resto
            avisos.append(f"no se pudo interpretar {item['boe_id']} ({type(error).__name__})")
            continue
        completar_reapertura(nuevo, documento, fetcher)
    return registros, avisos
