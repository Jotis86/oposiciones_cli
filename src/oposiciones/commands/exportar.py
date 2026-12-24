"""`oposiciones exportar`: JSON estables para una web estática."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Any

import typer

from .. import config, progreso, seguibles, web
from ..db import refresh_states
from ..errors import OposicionesError
from ..normalize import parse_date, today
from ..providers import boe, boe_convocatorias, boja, bopv, cyl, doga
from ..providers import correcciones as correcciones_boe
from ..runtime import State, cobertura_boe, emit, ensure_index, state_of
from .analizar import _from_record
from .common import apply_output, source_info, tipo_filter


def analizar_todas(
    state: State, records: list[dict[str, Any]]
) -> dict[str, dict[str, Any] | None]:
    """``analizar`` de cada ficha. Usa la caché: los anuncios del BOE ya se leyeron al
    actualizar y los PDF se guardan 7 días. Un fallo deja esa ficha sin análisis."""
    resultado: dict[str, dict[str, Any] | None] = {}
    fallos = 0
    sin_pdf = 0
    barra = progreso.Barra("Requisitos", len(records), "fichas")
    for n, record in enumerate(records):
        barra.avanza(n)
        ref = str(record["referencia"])
        try:
            resultado[ref] = _from_record(state, record, False)
        except ImportError:
            sin_pdf += 1
            resultado[ref] = None
        except Exception:  # noqa: BLE001 - una ficha no debe parar la exportación
            fallos += 1
            resultado[ref] = None
    barra.fin(f"{len(records) - fallos - sin_pdf} analizadas")
    if fallos:
        state.warnings.append(
            f"requisitos: {fallos} fichas sin análisis (sin documento o la fuente falló)"
        )
    if sin_pdf:
        state.warnings.append(
            f"requisitos: {sin_pdf} fichas con PDF no analizadas; instala el extra pdf"
        )
    return resultado


def _vigente(record: dict[str, Any], base: date) -> bool:
    """La misma regla que `buscar` sin --historico: plazo abierto o por abrir o, sin fin
    conocido, publicada hace poco."""
    if record.get("estado") in ("abierto", "proximo"):
        return True
    if any(p.get("fin") for p in record.get("plazos") or []):
        return False
    publicada = parse_date(record.get("fecha_publicacion"))
    return publicada is not None and (base - publicada).days <= config.DIAS_VIGENCIA_SIN_PLAZO


def solo_boe(
    state: State,
    records: list[dict[str, Any]],
    base: date,
    correcciones: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Fichas publicables solo con datos del BOE (licencia de reutilización clara).

    - Las fichas que ya salen del BOE se quedan tal cual.
    - Las del PAG que tienen anuncio en el BOE se rehacen desde ese anuncio con
      ``boe_convocatorias.registro`` (el mismo código, auditado, que construye las demás).
      Si con los datos del BOE ya no está vigente (p. ej. el PAG registraba una reapertura
      de plazo que el anuncio no recoge), no se publica.
    - Las del PAG sin anuncio en el BOE (solo en boletines autonómicos) no se publican.
    - Las que el BOE dejó sin efecto tampoco. El resto de ``correcciones`` se aplican.
    """
    salida: list[dict[str, Any]] = []
    vistos: set[str] = set()
    resumen = {"boe": 0, "rehechas": 0, "sin_boe": 0, "cerradas_segun_boe": 0, "fallos": 0,
               "plazas_ocultas": 0, "grupos_ocultos": 0, "anuladas": 0}
    # Plazas del PAG por anuncio del BOE: solo para comprobar las fichas rehechas (uso privado
    # en este equipo); no se publican.
    # Si alguna ficha del PAG de ese anuncio no da el dato, no hay con qué comparar (None).
    plazas_pag: dict[str, int | None] = {}
    grupos_pag: dict[str, set[str | None]] = {}
    for record in records:
        if not str(record.get("referencia") or "").startswith("BOE-") and record.get("boe_id"):
            valor = (record.get("plazas") or {}).get("convocadas")
            previo = plazas_pag.get(record["boe_id"], 0)
            plazas_pag[record["boe_id"]] = (
                None if valor is None or previo is None else previo + valor
            )
            grupos_pag.setdefault(record["boe_id"], set()).add(record.get("grupo_codigo"))
    for record in records:
        if str(record.get("referencia") or "").startswith("BOE-"):
            salida.append(record)
            vistos.add(str(record.get("boe_id") or record["referencia"]))
            resumen["boe"] += 1
    for record in records:
        if str(record.get("referencia") or "").startswith("BOE-"):
            continue
        boe_id = record.get("boe_id") or boe.extract_boe_id((record.get("enlaces") or {}).get("pdf"))
        if not boe_id:
            resumen["sin_boe"] += 1
            continue
        if boe_id in vistos:  # una resolución del BOE puede convocar varios cuerpos del PAG
            continue
        vistos.add(boe_id)
        suyas = (correcciones or {}).get(boe_id, [])
        if correcciones_boe.anulada(suyas):
            resumen["anuladas"] += 1
            continue
        try:
            documento = boe.fetch_document(state.fetcher, boe_id)
            publicado = parse_date(documento.get("fecha_publicacion"))
            if publicado is None:
                raise ValueError("sin fecha de publicación")
            item = {
                "boe_id": documento["boe_id"],
                "seccion": documento.get("seccion"),
                "titulo": documento.get("titulo"),
                "departamento": documento.get("organismo"),
                "epigrafe": None,
                "fecha_publicacion": documento.get("fecha_publicacion"),
            }
            nuevo = boe_convocatorias.registro_corregido(item, documento, publicado, suyas)
            boe_convocatorias.completar_reapertura(nuevo, documento, state.fetcher)
        except (OposicionesError, ValueError, KeyError):
            resumen["fallos"] += 1
            continue
        nuevo["source"] = {"name": "BOE - Documento", "url": documento.get("url_html")}
        # Las resoluciones con varios cuerpos dan las plazas en tablas de formatos muy distintos.
        # Si la suma del anuncio no coincide con la del PAG, no se publica la cifra: mejor
        # remitir a las bases que dar un número equivocado.
        convocadas = (nuevo.get("plazas") or {}).get("convocadas")
        if convocadas is not None and plazas_pag.get(boe_id) not in (None, convocadas):
            nuevo["plazas"] = dict.fromkeys(nuevo["plazas"])
            nuevo["raw"]["turnos"] = {}
            resumen["plazas_ocultas"] += 1
        # Lo mismo con el grupo leído en el texto: si no coincide con los del PAG, sin grupo. El que
        # fijan la subescala, una ley o la tasa vale más que el del PAG, que a veces se equivoca
        # (daba C1 a un Técnico de Administración General).
        del_pag = grupos_pag.get(boe_id, set()) - {None}
        nuestros = set((nuevo.get("raw") or {}).get("grupos") or []) or (
            {nuevo["grupo_codigo"]} if nuevo.get("grupo_codigo") else set()
        )
        raw = nuevo.get("raw") or {}
        leido = raw.get("grupo_origen") in (None, "anuncio", "promocion") and not raw.get(
            "grupo_confirmado"
        )
        if leido and nuestros and del_pag and nuestros != del_pag:
            nuevo["grupo_codigo"] = None
            nuevo["grupo"] = ""
            for clave in ("grupos", "grupo_origen", "grupo_evidencia", "grupo_incompleto"):
                (nuevo.get("raw") or {}).pop(clave, None)
            resumen["grupos_ocultos"] += 1
        refresh_states(nuevo, base)
        if not _vigente(nuevo, base):
            resumen["cerradas_segun_boe"] += 1
            continue
        salida.append(nuevo)
        resumen["rehechas"] += 1
    if resumen["sin_boe"]:
        state.warnings.append(
            f"solo BOE: {resumen['sin_boe']} convocatorias del PAG sin anuncio en el BOE no se publican"
        )
    if resumen["cerradas_segun_boe"]:
        state.warnings.append(
            f"solo BOE: {resumen['cerradas_segun_boe']} ya no están vigentes según su anuncio del BOE"
        )
    if resumen["plazas_ocultas"]:
        state.warnings.append(
            f"solo BOE: {resumen['plazas_ocultas']} fichas sin número de plazas (el anuncio no "
            "permite sumarlas con seguridad)"
        )
    if resumen["grupos_ocultos"]:
        state.warnings.append(
            f"solo BOE: {resumen['grupos_ocultos']} fichas sin grupo (el del anuncio no cuadra)"
        )
    if resumen["fallos"]:
        state.warnings.append(f"solo BOE: {resumen['fallos']} anuncios no se pudieron rehacer")
    return salida, resumen


def _doga(
    state: State, base: date, historico: bool
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Fichas vigentes del Diario Oficial de Galicia y su análisis."""
    barra = progreso.Barra("Diario Oficial de Galicia", config.BOE_DIAS, "días")
    fichas, analisis, avisos = doga.sincronizar(
        state.fetcher, base - timedelta(days=config.BOE_DIAS), base, lambda n, _: barra.avanza(n)
    )
    for ficha in fichas:
        refresh_states(ficha, base)
    fichas = [f for f in fichas if historico or _vigente(f, base)]
    barra.fin(f"{len(fichas)} convocatorias")
    state.warnings.extend(avisos)
    return fichas, analisis


def _cyl(
    state: State, base: date
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Fichas vigentes de la Junta de Castilla y León; ninguna, con aviso, si no responde."""
    try:
        fichas, analisis, avisos = cyl.sincronizar(state.fetcher, base)
    except OposicionesError as error:
        state.warnings.append(f"Castilla y León: no se pudo leer ({error})")
        return [], {}
    for ficha in fichas:
        refresh_states(ficha, base)
    state.warnings.extend(avisos)
    return fichas, analisis


def _bopv(
    state: State, base: date, historico: bool
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Fichas vigentes del Boletín Oficial del País Vasco y su análisis."""
    fichas, analisis, avisos = bopv.sincronizar(
        state.fetcher, base - timedelta(days=config.BOE_DIAS), base
    )
    for ficha in fichas:
        refresh_states(ficha, base)
    fichas = [f for f in fichas if historico or _vigente(f, base)]
    state.warnings.extend(avisos)
    return fichas, analisis


def _boja(
    state: State, base: date, historico: bool
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Fichas vigentes del Boletín Oficial de la Junta de Andalucía y su análisis."""
    fichas, analisis, avisos = boja.sincronizar(
        state.fetcher, base - timedelta(days=config.BOE_DIAS), base
    )
    for ficha in fichas:
        refresh_states(ficha, base)
    fichas = [f for f in fichas if historico or _vigente(f, base)]
    state.warnings.extend(avisos)
    return fichas, analisis


def register(app: typer.Typer) -> None:
    @app.command(
        "exportar",
        rich_help_panel="Avanzado",
        help=(
            "Exporta el índice a JSON para una web estática: meta.json, convocatorias.json, "
            "indice.json y seguibles.json. No descarga nada si ya hay índice; ejecuta antes `actualizar`. "
            "--requisitos sí lee los anuncios del BOE y los PDF de las bases (con caché)."
        ),
    )
    def exportar(
        ctx: typer.Context,
        out: Annotated[
            Path, typer.Option("--out", "-o", help="Directorio de salida.")
        ] = Path("web-data"),
        historico: Annotated[
            bool,
            typer.Option(
                "--historico",
                help="Incluye convocatorias cerradas y antiguas (por defecto solo las vigentes).",
            ),
        ] = False,
        incluir_bolsas: Annotated[
            bool, typer.Option("--incluir-bolsas", help="Incluye bolsas de empleo.")
        ] = False,
        requisitos: Annotated[
            bool,
            typer.Option(
                "--requisitos",
                help="Añade a cada ficha lo que extrae `analizar` (titulación, tasa, "
                "requisitos, pruebas, temario).",
            ),
        ] = False,
        solo_boe_: Annotated[
            bool,
            typer.Option(
                "--solo-boe",
                help="Publica solo datos del BOE (licencia de reutilización clara): las fichas "
                "del PAG se rehacen desde su anuncio del BOE y las que no tienen anuncio se omiten.",
            ),
        ] = False,
        con_doga: Annotated[
            bool,
            typer.Option(
                "--con-doga",
                help="Añade las convocatorias de la Xunta y del Servicio Gallego de Salud que "
                "publica el Diario Oficial de Galicia. Si el DOG falla, se exporta sin ellas.",
            ),
        ] = False,
        con_cyl: Annotated[
            bool,
            typer.Option(
                "--con-cyl",
                help="Añade las convocatorias de la Junta de Castilla y León, de sus datos "
                "abiertos. Si no responden, se exporta sin ellas.",
            ),
        ] = False,
        con_bopv: Annotated[
            bool,
            typer.Option(
                "--con-bopv",
                help="Añade las convocatorias del Gobierno Vasco y de Osakidetza que publica el "
                "Boletín Oficial del País Vasco. Si no responde, se exporta sin ellas.",
            ),
        ] = False,
        con_boja: Annotated[
            bool,
            typer.Option(
                "--con-boja",
                help="Añade las convocatorias de la Junta de Andalucía y sus agencias que publica el "
                "BOJA. Si no responde, se exporta sin ellas.",
            ),
        ] = False,
        seguibles_: Annotated[
            int,
            typer.Option(
                "--seguibles",
                min=0,
                metavar="DIAS",
                help="Lista también las convocatorias no locales del BOE de los últimos DIAS, "
                "abiertas o cerradas, para poder seguirlas (la web usa 540; 0: ninguna). La "
                "primera vez descarga el sumario de cada día.",
            ),
        ] = 0,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
    ) -> None:
        """Escribe los ficheros y muestra un resumen de lo exportado."""
        state = state_of(ctx)
        apply_output(state, output_format, None, 1)

        def run():
            index = ensure_index(state)
            base = today()
            records = index.records(
                vigentes=not historico,
                tipo=tipo_filter(incluir_bolsas),
                base=base,
            )
            resumen_boe = None
            if solo_boe_:
                # Solo se rehacen las fichas que se iban a publicar (las vigentes): recorrer
                # todo el índice del PAG supondría descargar miles de anuncios del BOE.
                records, resumen_boe = solo_boe(
                    state, records, base,
                    json.loads(index.meta().get("boe_correcciones") or "{}"),
                )
                if not historico:
                    records = [r for r in records if _vigente(r, base)]
                records.sort(key=lambda r: str(r.get("referencia")))
            analisis = analizar_todas(state, records) if requisitos else None
            fuentes: tuple[str, ...] = ("BOE",) if solo_boe_ else ("BOE", "PAG")
            if con_doga:
                gallegas, suyos = _doga(state, base, historico)
                records = [*records, *gallegas]
                if analisis is not None:
                    analisis.update(suyos)
                fuentes = (*fuentes, "DOG")
            if con_cyl:
                castellanas, suyos = _cyl(state, base)
                records = [*records, *castellanas]
                if analisis is not None:
                    analisis.update(suyos)
                fuentes = (*fuentes, "CYL")
            if con_bopv:
                vascas, suyos = _bopv(state, base, historico)
                records = [*records, *vascas]
                if analisis is not None:
                    analisis.update(suyos)
                fuentes = (*fuentes, "BOPV")
            if con_boja:
                andaluzas, suyos = _boja(state, base, historico)
                records = [*records, *andaluzas]
                if analisis is not None:
                    analisis.update(suyos)
                fuentes = (*fuentes, "BOJA")
            documentos = web.construir(
                records,
                fuente=source_info(index),
                cobertura_boe=cobertura_boe(index),
                vigentes=not historico,
                incluir_bolsas=incluir_bolsas,
                base=base,
                indice_actualizado=index.meta().get("last_sync_iso"),
                analisis=analisis,
                fuentes=fuentes,
                # Semanas completas hasta la última actualización del índice, no hasta hoy:
                # con un índice de hace días la última semana saldría a medias.
                por_semana=web.publicadas_por_semana(
                    [
                        r for r in index.records(tipo=tipo_filter(incluir_bolsas), base=base)
                        # Con --solo-boe se cuentan solo publicaciones del BOE.
                        if not solo_boe_ or str(r.get("referencia")).startswith("BOE-") or r.get("boe_id")
                    ],
                    base=parse_date((index.meta().get("last_sync_iso") or "")[:10]) or base,
                    desde=parse_date(index.boe_desde()),
                ),
            )
            pasadas, avisos = seguibles.listar(state.fetcher, base, seguibles_)
            state.warnings.extend(avisos)
            documentos["seguibles.json"] = {
                "schema_version": web.SCHEMA_VERSION,
                "convocatorias": pasadas,
            }
            ficheros = web.escribir(out, documentos)
            meta = documentos["meta.json"]
            return {
                "directorio": str(out.expanduser()),
                "schema_version": web.SCHEMA_VERSION,
                "indice_actualizado": meta["indice_actualizado"],
                "estados_a_fecha": meta["estados_a_fecha"],
                "convocatorias": meta["totales"]["convocatorias"],
                "seleccion": meta["seleccion"],
                **({"solo_boe": resumen_boe} if resumen_boe is not None else {}),
                "ficheros": ficheros,
                "cobertura_boe": meta["cobertura_boe"],
            }

        emit(run, state)
