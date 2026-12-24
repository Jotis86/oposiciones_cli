"""CIDO (Cataluña): procesos inventados con la estructura de los reales, sin red."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from oposiciones import web
from oposiciones.cache import Cache
from oposiciones.db import refresh_states
from oposiciones.errors import ApiChangedError, OposicionesError
from oposiciones.http import Fetcher
from oposiciones.normalize import fuente_de
from oposiciones.providers import cido

BASE = date(2026, 12, 24)
BOPG = {"fase": "Bases específiques. Convocatòria. Temari", "butlleti": "BOPG", "dataPublicacio": "2026-12-10",
        "resum": "Anunci de Maria Exemple", "urlPdf": "https://ejemplo.test/a.pdf", "urlHtml": None}
OFERTA = {**BOPG, "fase": "Oferta pública", "butlleti": "BOE", "dataPublicacio": "2026-12-20",
          "urlHtml": "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-1"}


def atributos(**cambios):
    return {
        "institucioDesenvolupat": "Ajuntament d'Olot", "idAmbit": 6, "titol": "2 places d'Educador social",
        "borsaTreball": False, "dataInici": None, "dataFinalitzacio": "2027-01-12", "observacionsTermini": None,
        "idSistemaSeleccio": 4, "idTipusPersonal": 10, "idGrupTitulacio": 2,
        "titulacioRequerida": "Grau o diplomatura en educació social", "altresRequisits": "Nivell C1 de català",
        "numPlaces": 2, "placesReservadesDiscapacitat": None, "observacions": None,
        "accesTramit": "mailto:alguien@ejemplo.test", "idEstat": 3, "urlCido": "https://cido.diba.cat/oposicions/7",
    } | cambios


def fila(anuncios=(BOPG,), **cambios):
    return {**atributos(**cambios), "id": "7", "anuncios": list(anuncios)}


def respuesta(*filas, total=None, anuncios=(BOPG,)):
    ids = [{"id": str(n), "type": "oposicions-documents"} for n in range(len(anuncios))]
    return json.dumps({
        "data": [{"id": str(n), "attributes": a, "relationships": {"documents": {"data": ids}}}
                 for n, a in enumerate(filas, 1)],
        "included": [{"id": str(n), "attributes": a} for n, a in enumerate(anuncios)],
        "meta": {"totalResourceCount": len(filas) if total is None else total},
    }).encode()


@pytest.mark.parametrize(("cambios", "vale"), [
    ({}, True),
    ({"idSistemaSeleccio": 6}, True),
    ({"idSistemaSeleccio": 2}, False),
    ({"borsaTreball": True}, False),
    ({"idTipusPersonal": 12}, False),
    ({"idAmbit": 10}, False),
    ({"idEstat": 4}, False),
    ({"observacions": "Cal ser personal amb vincle fix"}, False),
    ({"observacions": "Contracte de relleu"}, False),
    ({"observacionsTermini": "Data orientativa; si teniu algun dubte, consulteu l'ens"}, False),
    ({"observacionsTermini": "Obert fins a trobar la persona candidata adequada"}, False),
])
def test_que_entra(cambios, vale):
    assert cido.es_convocatoria(fila(**cambios)) is vale


def test_ficha_de_personal_laboral():
    f = web.ficha(refresh_states(cido.registro(fila()), BASE))
    assert f["referencia"] == "CIDO-7" and fuente_de(f["referencia"]) == f["fuente"] == "CIDO"
    assert (f["titulo"], f["organismo"]) == ("Educador social", "Ayuntamiento de Olot")
    assert (f["comunidad"], f["provincia"]) == ("CATALUÑA", "GIRONA")
    assert f["grupo_codigo"] is None and f["laboral"] and f["nivel_exigido"] == "A2"
    assert (f["cierre"], f["cierre_estimado"], f["fecha_publicacion"]) == ("2027-01-12", False, "2026-12-10")
    assert f["plazas"] == 2 and f["requisitos"] == "Nivell C1 de català"
    # Ni correos ni el texto de los anuncios, que puede llevar nombres.
    assert f["enlaces"]["web"] is None and "Exemple" not in json.dumps(f) and "@" not in json.dumps(f)


def test_funcionario_con_grupo_y_sin_titulacion():
    f = web.ficha(refresh_states(cido.registro(
        fila(idTipusPersonal=5, idGrupTitulacio=3, titulacioRequerida="Vegeu les bases")), BASE))
    assert f["grupo_codigo"] == "C1" and f["titulacion"] is None and "nivel_exigido" not in f
    assert cido.registro(fila(idTipusPersonal=5, idGrupTitulacio=7))["grupo_codigo"] is None


@pytest.mark.parametrize(("texto", "grupo", "nivel"), [
    ("Certificat d'escolaritat", 5, "SIN"),
    ("Sense requisits de titulació", 5, "SIN"),
    ("Títol d'educació secundària obligatòria (ESO), o superior", 4, "C2"),
    ("Cicles Formatius de Grau Mitjà", 4, None),
    ("Batxillerat o tècnic", 3, "C1"),
    ("Cicle Formatiu de Grau Superior en Educació infantil", 3, "B"),
    ("Grau o llicenciatura en Dret", 1, "A1"),
    ("Grau en Dret", 7, None),
    ("Màster o doctorat en telecomunicacions", 1, None),
    ("Batxillerat", 1, None),
    ("", 1, None),
])
def test_nivel_solo_si_cuadra_con_el_grupo(texto, grupo, nivel):
    assert cido.nivel(texto, grupo) == nivel


@pytest.mark.parametrize(("catalan", "castellano"), [
    ("Ajuntament d'Olot", "Ayuntamiento de Olot"),
    ("Ajuntament del Vendrell", "Ayuntamiento de El Vendrell"),
    ("Ajuntament de les Borges Blanques", "Ayuntamiento de Les Borges Blanques"),
    ("Ajuntament de la Roca del Vallès", "Ayuntamiento de La Roca del Vallès"),
    ("Ajuntament de l'Hospitalet de Llobregat", "Ayuntamiento de L'Hospitalet de Llobregat"),
    ("Ajuntament de Lleida", "Ayuntamiento de Lleida"),
    ("Consell Comarcal del Baix Ebre", "Consell Comarcal del Baix Ebre"),
])
def test_organismo_como_en_el_boe(catalan, castellano):
    assert cido._organismo(catalan) == castellano


def test_provincia_del_boletin_antes_que_la_del_cido():
    assert cido.registro(fila(idAmbit=5))["provincia"] == "GIRONA"
    tablon = {**BOPG, "butlleti": "TA"}
    assert cido.registro(fila([tablon], idAmbit=5))["provincia"] == "BARCELONA"
    assert cido.registro(fila([tablon], idAmbit=4, titol="1 plaça de Metge (Tarragona)"))["provincia"] == "TARRAGONA"
    assert cido.registro(fila([tablon], idAmbit=4))["provincia"] == ""


def test_palabras_en_castellano_solo_para_buscar():
    assert cido.palabras("Infermers i Tècnic de neteja") == "enfermero técnico limpieza"
    assert "jefe" not in cido.palabras("Operador - Caps de setmana i festius")


def test_el_boe_manda_salvo_la_oferta_de_empleo():
    boe = {**OFERTA, "fase": "Convocatòria"}
    assert cido.en_boe(fila([BOPG, boe])) == {"BOE-A-2026-1"}
    assert cido.en_boe(fila([BOPG, OFERTA])) == set()
    assert cido.registro(fila([BOPG, OFERTA]))["fecha_publicacion"] == "2026-12-10"


@pytest.mark.parametrize("cambios", [{"dataFinalitzacio": None}, {"urlCido": None}, {"dataInici": "2027-02-01"}])
def test_sin_datos_basicos_no_hay_ficha(cambios):
    assert cido.registro(fila(**cambios)) is None


@pytest.mark.parametrize("cuerpo", [
    b"<html>", b"{}", b"[]", respuesta(atributos(), total=2), respuesta({"titol": "x"}),
])
def test_si_cambia_la_api_se_nota(cuerpo):
    with pytest.raises(ApiChangedError):
        cido.parse_oposicions(cuerpo)


def _fetcher(tmp_path, cuerpo, estado=200):
    respuesta = httpx.Response(estado, content=cuerpo)
    return Fetcher(Cache(tmp_path), pacing=0, transport=httpx.MockTransport(lambda _: respuesta))


def test_sincronizar(tmp_path):
    cuerpo = respuesta(atributos(), atributos(dataFinalitzacio="2026-12-01"), atributos(dataFinalitzacio=None),
                       atributos(dataFinalitzacio="2027-01-20"))
    boe = [{"organismo": "Ayuntamiento de Olot", "plazos": [{"fin": "2027-01-20"}]}]
    fichas, analisis, avisos = cido.sincronizar(_fetcher(tmp_path, cuerpo), BASE, boe)
    assert [f["referencia"] for f in fichas] == ["CIDO-1"] == list(analisis)
    assert avisos == ["CIDO: 1 convocatorias sin fecha de cierre no se publican"]


def test_si_no_responde_lanza_un_error_del_cli(tmp_path):
    with pytest.raises(OposicionesError):
        cido.sincronizar(_fetcher(tmp_path, b"", 404), BASE)


def test_cita_propia():
    citas = [a["nombre"] for a in web.construir(
        [], fuente={}, cobertura_boe=None, base=BASE, fuentes=("BOE", "CIDO"))["meta.json"]["atribucion"]]
    assert citas == ["Boletín Oficial del Estado (BOE)", "Procesos selectivos de Cataluña (CIDO)"]
