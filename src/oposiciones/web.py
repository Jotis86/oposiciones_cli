"""Exportación del índice a JSON estables para una web estática (Astro u otra).

La lógica (parsers, plazos, grupos) sigue en Python; la web solo lee estos ficheros. Se
exportan los campos de la ficha y los enlaces oficiales, nunca ``raw``, textos de los
anuncios ni PDFs.

Ficheros (``SCHEMA_VERSION`` cambia si se rompe la forma):

- ``meta.json``: versión, cuándo se actualizó el índice, fuentes, cobertura del BOE y aviso.
- ``convocatorias.json``: fichas completas, para generar una página por convocatoria. Con
  ``--requisitos`` llevan ``analisis`` (lo que extrae ``analizar``).
- ``indice.json``: filas ligeras para buscar y filtrar en el navegador.
- ``seguibles.json``: convocatorias pasadas que se pueden seguir (ver ``seguibles``).
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from . import geografia
from .niveles import exige_doctorado, nivel_exigido, para_web, titulacion_generica
from .normalize import parse_date, today
from .plazos import PLAZO_ESTIMADO, festivos_nacionales
from .providers.pag import compact

SCHEMA_VERSION = 1

AVISO = (
    "Proyecto no oficial, sin relación con ninguna administración. "
    "La convocatoria oficial y sus bases prevalecen siempre sobre estos datos. Los cierres "
    "marcados como estimados se calculan desde la publicación y hay que comprobarlos."
)

# Cómo citar cada fuente al publicar estos datos.
# - BOE: licencia tipo de la AEBOE (Resolución de 27 de junio de 2024), cláusula cuarta.2: al
#   adaptar o reorganizar los datos, "Basado en datos de la Agencia Estatal Boletín Oficial del
#   Estado" con enlace obligatorio a https://www.boe.es. Hay que identificar las adaptaciones y no
#   sugerir carácter oficial ni patrocinio.
# - PAG: su aviso legal no concede licencia de reutilización expresa; solo prohíbe reproducir
#   "sin citar su origen o solicitar autorización". Se cita el origen; antes de publicar conviene
#   confirmar con el Ministerio.
ATRIBUCION = [
    {
        "nombre": "Boletín Oficial del Estado (BOE)",
        "titular": "Agencia Estatal Boletín Oficial del Estado",
        "cita": "Basado en datos de la Agencia Estatal Boletín Oficial del Estado",
        "url": "https://www.boe.es",
        "condiciones": "https://www.boe.es/informacion/aviso_legal/index.php",
    },
    {
        # Aviso legal del portal de la Xunta, que nombra el DOG: permite reproducir, modificar y
        # distribuir, también con fines comerciales, citando la fuente y sin desnaturalizarlo.
        "nombre": "Diario Oficial de Galicia (DOG)",
        "titular": "Xunta de Galicia",
        "cita": "Basado en datos del Diario Oficial de Galicia (Xunta de Galicia)",
        "url": "https://www.xunta.gal/diario-oficial-galicia",
        "condiciones": "https://www.xunta.gal/aviso-legal-do-portal-da-xunta",
    },
    {
        # CC BY 4.0, según la ficha del conjunto de datos y los términos de uso del portal.
        "nombre": "Empleo público de Castilla y León (BOCYL)",
        "titular": "Junta de Castilla y León",
        "cita": "Basado en datos abiertos de la Junta de Castilla y León (CC BY 4.0)",
        "url": "https://datosabiertos.jcyl.es/web/jcyl/set/es/sector-publico/convocatoriaspublicas/1284165772128",
        "condiciones": "https://datosabiertos.jcyl.es/web/es/catalogo-datos/terminos.html",
    },
    {
        # CC BY 4.0, según la ficha del conjunto de datos en datos.gob.es.
        "nombre": "Boletín Oficial del País Vasco (BOPV)",
        "titular": "Gobierno Vasco",
        "cita": "Basado en datos del Boletín Oficial del País Vasco, de Open Data Euskadi (CC BY 4.0)",
        "url": "https://opendata.euskadi.eus/api-bopv/?api=bopv",
        "condiciones": "https://www.euskadi.eus/gobierno-vasco/-/informacion-legal-opendata/",
    },
    {
        "nombre": "Boletín Oficial de la Junta de Andalucía (BOJA)",
        "titular": "Junta de Andalucía",
        "cita": "Basado en datos del Boletín Oficial de la Junta de Andalucía (CC BY 4.0)",
        "url": "https://www.juntadeandalucia.es/boja",
        "condiciones": "https://www.juntadeandalucia.es/datosabiertos/portal/dataset/boja-disposiciones-del-ano-2026",
    },
    {
        "nombre": "Punto de Acceso General (PAG)",
        "titular": "Ministerio para la Transformación Digital y de la Función Pública",
        "cita": "Origen de los datos: Punto de Acceso General, Ministerio para la Transformación "
        "Digital y de la Función Pública",
        "url": "https://administracion.gob.es/empleopublico",
        "condiciones": "https://administracion.gob.es/pag_Home/avisoLegal.html",
    },
]
# Clave de la fuente → siglas de su diario, cuando no son las mismas.
_DIARIO = {"CYL": "BOCYL"}

# Campos de la ficha que no están en ``compact``. Son datos cortos y estructurados de la
# fuente (titulación, requisitos), no el texto del anuncio.
FICHA_EXTRA = (
    "descripcion",
    "titulacion",
    "requisitos",
    "observaciones",
    "nivel_titulacion",
    "grupo",
    "unidad",
    "boe_id",
    "diario",
    "fecha_disposicion",
)

DISPOSICION_CAMPOS = (
    "id",
    "descripcion",
    "fuente",
    "fecha_disposicion",
    "fecha_publicacion",
    "mas_informacion",
)

# Lo justo para listar, buscar y filtrar sin cargar las fichas.
INDICE_CAMPOS = (
    "referencia",
    "titulo",
    "organismo",
    "ambito",
    "comunidad",
    "provincia",
    "grupo_codigo",
    "tipo",
    "seleccion",
    "via",
    "fecha_publicacion",
    "cierre",
    "cierre_estimado",
    "estado",
    "plazas",
    "plazas_libres",
    "plazas_internas",
    "plazas_discapacidad",
    "fuente",
)


def _vacio(value: Any) -> Any:
    """Cadenas vacías como ``null``: la web no tiene que distinguir "" de "no se sabe"."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


def ficha(record: dict[str, Any]) -> dict[str, Any]:
    """Ficha pública de una convocatoria.

    ``estado``, ``cierre`` y ``dias_restantes`` valen para la fecha de exportación; la web
    debe recalcularlos con ``plazos`` y la fecha del visitante.
    """
    data = compact(record)
    for key in FICHA_EXTRA:
        data[key] = record.get(key)
    raw = record.get("raw") or {}
    data["plazas_detalle"] = {**(record.get("plazas") or {}), **(raw.get("turnos") or {})}
    # Para «¿a qué me puedo presentar?»: si vale cualquier carrera o si hace falta un doctorado.
    # Con varios grupos o varios puestos la titulación puede ser solo la de uno: no se dice nada.
    nivel = None
    if not record.get("grupo_codigo") and not raw.get("grupos"):
        if ";" not in str(record.get("titulo") or ""):
            if raw.get("titulacion_origen"):
                # No la dice la convocatoria, sino una norma, y con ella el nivel.
                data["titulacion_origen"], nivel = raw["titulacion_origen"], raw.get("nivel_exigido")
            else:
                nivel = nivel_exigido(record.get("titulacion"))
        if nivel:
            data["nivel_exigido"] = nivel
    if record.get("grupo_codigo") or nivel:
        if titulacion_generica(record.get("titulacion")):
            data["titulacion_generica"] = True
        if exige_doctorado(record.get("titulacion")):
            data["exige_doctorado"] = True
    # Sin fecha de cierre: la frase del anuncio que da el plazo ("…desde la publicación en el
    # «Diari Oficial de la Generalitat de Catalunya»").
    data["plazo_segun_anuncio"] = None if record.get("plazos") else raw.get("plazo_texto")
    data["plazos"] = [
        {
            "inicio": plazo.get("inicio"),
            "fin": plazo.get("fin"),
            "estimado": plazo.get("plazo_id") == PLAZO_ESTIMADO,
            "mas_informacion": plazo.get("mas_informacion"),
        }
        for plazo in record.get("plazos") or []
    ]
    data["disposiciones"] = [
        {key: disposicion.get(key) for key in DISPOSICION_CAMPOS}
        for disposicion in record.get("disposiciones") or []
        if isinstance(disposicion, dict)
    ]
    # Solo URLs: el PAG a veces pone el título de la resolución en el campo del PDF.
    data["enlaces"] = {
        clave: valor if isinstance(valor, str) and valor.startswith(("http://", "https://"))
        else None
        for clave, valor in (record.get("enlaces") or {}).items()
    }
    return _limpiar(data)


def _limpiar(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _limpiar(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_limpiar(item) for item in value]
    return _vacio(value)


def _dato(campo: Any) -> dict[str, Any] | None:
    if not isinstance(campo, dict) or campo.get("valor") is None:
        return None
    return {
        "valor": campo["valor"],
        "confianza": campo.get("confianza"),
        "evidencia": campo.get("evidencia"),
    }


def _tasa(campo: Any) -> dict[str, Any] | None:
    """Con plazas de varios grupos no hay un importe único: ``valor`` es ``null`` y va por grupo."""
    if isinstance(campo, dict) and campo.get("por_grupo"):
        return {"valor": None, "confianza": campo.get("confianza"), "evidencia": None,
                "por_grupo": campo["por_grupo"]}
    return _dato(campo)


def analisis_publico(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """Lo que la web muestra de ``analizar``: datos con su evidencia y los avisos.

    Sin el texto completo ni rutas locales. Lo que no se pudo extraer queda ``null`` o vacío.
    """
    if not payload:
        return None
    extraido = payload.get("extraido") or {}
    temario = extraido.get("temario") or None
    fuente = payload.get("fuente") or {}
    return _limpiar({
        "titulacion": _dato(extraido.get("titulacion")),
        "tasa": _tasa(extraido.get("tasa")),
        "plazas": _dato(extraido.get("plazas")),
        "requisitos": list(extraido.get("requisitos") or []),
        "pruebas": list(extraido.get("pruebas") or []),
        "temario": {
            "temas": temario.get("temas"),
            "rango": temario.get("rango"),
            "programa": temario.get("programa"),
            "bloques": temario.get("bloques"),
        } if isinstance(temario, dict) else None,
        # Boletín, número, fecha y enlace de las bases cuando el BOE solo anuncia la convocatoria.
        "bases": extraido.get("bases") or None,
        "avisos": list(payload.get("warnings") or []),
        "fuente": {"tipo": fuente.get("tipo"), "url": fuente.get("url")},
    })


def publicadas_por_semana(
    records: Iterable[dict[str, Any]], *, base: date, desde: date | None, semanas: int = 6
) -> list[dict[str, Any]]:
    """Convocatorias publicadas en cada una de las últimas semanas completas (lunes a domingo).

    Se cuenta sobre todo el índice, no solo lo vigente: si no, las semanas antiguas saldrían
    bajas porque muchas ya han cerrado. Solo semanas enteras dentro de la cobertura del BOE.
    """
    lunes_actual = base - timedelta(days=base.weekday())
    inicios = [lunes_actual - timedelta(weeks=n) for n in range(semanas, 0, -1)]
    if desde is not None:
        inicios = [d for d in inicios if d >= desde]
    cuentas = {d: 0 for d in inicios}
    for record in records:
        publicada = parse_date(record.get("fecha_publicacion"))
        if publicada is None:
            continue
        lunes = publicada - timedelta(days=publicada.weekday())
        if lunes in cuentas:
            cuentas[lunes] += 1
    return [{"semana": d.isoformat(), "convocatorias": n} for d, n in cuentas.items()]


def fila_indice(item: dict[str, Any]) -> dict[str, Any]:
    return {key: item.get(key) for key in INDICE_CAMPOS}


def meta(
    *,
    fichas: list[dict[str, Any]],
    fuente: dict[str, Any],
    cobertura_boe: dict[str, Any] | None,
    vigentes: bool,
    incluir_bolsas: bool,
    base: date,
    indice_actualizado: str | None,
    por_semana: list[dict[str, Any]] | None = None,
    fuentes: tuple[str, ...] = ("BOE", "PAG"),
) -> dict[str, Any]:
    estados: dict[str, int] = {}
    for item in fichas:
        estado = str(item.get("estado") or "desconocido")
        estados[estado] = estados.get(estado, 0) + 1
    return {
        "schema_version": SCHEMA_VERSION,
        # Cuándo se descargaron las fuentes; puede ser anterior a ``estados_a_fecha``.
        "indice_actualizado": indice_actualizado,
        # Día con el que se calcularon ``estado``, ``cierre`` y ``dias_restantes``.
        "estados_a_fecha": base.isoformat(),
        "seleccion": {
            "solo_vigentes": vigentes,
            "incluye_bolsas": incluir_bolsas,
            "requisitos": any("analisis" in item for item in fichas),
            "fuentes": list(fuentes),
        },
        "totales": {
            "convocatorias": len(fichas),
            "por_fuente": {
                nombre: sum(1 for item in fichas if item.get("fuente") == nombre)
                for nombre in dict.fromkeys(("PAG", "BOE", *fuentes))
            },
            "por_estado": dict(sorted(estados.items())),
        },
        "fuente_pag": (
            {key: fuente.get(key) for key in ("name", "url", "fetched_at") if key in fuente}
            if "PAG" in fuentes
            else None
        ),
        "cobertura_boe": cobertura_boe,
        # Para pintar el calendario: los mismos que descuenta el cierre estimado. No incluye
        # los autonómicos ni los locales.
        "publicadas_por_semana": por_semana or [],
        "festivos_nacionales": sorted(
            dia.isoformat()
            for anio in (base.year, base.year + 1)
            for dia in festivos_nacionales(anio)
        ),
        # Nombres de lugar que entiende la búsqueda ("Euskadi", "Vizcaya", "Gerona").
        "lugares": geografia.lugares(),
        # Qué grupos encajan con cada nivel de estudios y cuáles hay que confirmar.
        "estudios": para_web(),
        "aviso": AVISO,
        "atribucion": [
            a for a in ATRIBUCION if any(f"({_DIARIO.get(f, f)})" in a["nombre"] for f in fuentes)
        ],
    }


def construir(
    records: Iterable[dict[str, Any]],
    *,
    fuente: dict[str, Any],
    cobertura_boe: dict[str, Any] | None,
    vigentes: bool = True,
    incluir_bolsas: bool = False,
    base: date | None = None,
    indice_actualizado: str | None = None,
    analisis: dict[str, dict[str, Any] | None] | None = None,
    por_semana: list[dict[str, Any]] | None = None,
    fuentes: tuple[str, ...] = ("BOE", "PAG"),
) -> dict[str, Any]:
    """Los tres documentos de la exportación, por nombre de fichero.

    ``analisis`` va por referencia; si se pasa, todas las fichas llevan la clave (``null``
    cuando no hay análisis), para que la web distinga "no se miró" de "no hay"."""
    fichas = []
    for record in records:
        item = ficha(record)
        ref = str(record.get("referencia"))
        if analisis is not None:
            item["analisis"] = analisis_publico(analisis.get(ref))
        fichas.append(item)
    fichas.sort(key=lambda item: str(item.get("referencia")))
    return {
        "meta.json": meta(
            fichas=fichas,
            fuente=fuente,
            cobertura_boe=cobertura_boe,
            vigentes=vigentes,
            incluir_bolsas=incluir_bolsas,
            base=base or today(),
            indice_actualizado=indice_actualizado,
            por_semana=por_semana,
            fuentes=fuentes,
        ),
        "convocatorias.json": {
            "schema_version": SCHEMA_VERSION,
            "convocatorias": fichas,
        },
        "indice.json": {
            "schema_version": SCHEMA_VERSION,
            "campos": list(INDICE_CAMPOS),
            "filas": [fila_indice(item) for item in fichas],
        },
    }


def escribir(directorio: Path, documentos: dict[str, Any]) -> list[dict[str, Any]]:
    """Escribe cada documento de forma atómica (temporal + rename) y devuelve un resumen.

    Una exportación interrumpida no deja un JSON a medias que rompa el build de la web.
    """
    destino = directorio.expanduser()
    destino.mkdir(parents=True, exist_ok=True)
    escritos: list[dict[str, Any]] = []
    for nombre, contenido in documentos.items():
        texto = json.dumps(contenido, ensure_ascii=False, separators=(",", ":"))
        fd, temporal = tempfile.mkstemp(prefix=f".{nombre}.", dir=destino)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(texto + "\n")
            # mkstemp crea 0600; la web la sirve otro usuario o un CI.
            os.chmod(temporal, 0o644)
            os.replace(temporal, destino / nombre)
        except BaseException:
            Path(temporal).unlink(missing_ok=True)
            raise
        escritos.append(
            {"fichero": nombre, "bytes": len(texto.encode("utf-8")) + 1}
        )
    return escritos
