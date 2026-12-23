"""Correcciones del BOE posteriores a una convocatoria. Textos recortados de anuncios reales
(Atarfe, La Nucia, Hernani, la Mancomunitat de la Safor y la Universidad de Zaragoza)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from oposiciones import geografia
from oposiciones.cache import Cache
from oposiciones.db import refresh_states
from oposiciones.http import Fetcher, set_default_transport
from oposiciones.providers import boe
from oposiciones.providers import boe_convocatorias as bc
from oposiciones.providers import correcciones as corr

TITULO = ("Resolución de 12 de noviembre de 2026, del Ayuntamiento de Armilla (Granada), referente "
          "a la convocatoria para proveer varias plazas.")
TEXTO = (
    "Una plaza de Técnico/a de Biblioteca, por el sistema de oposición, en turno libre.\n\n"
    "Una plaza de Arquitecto/a Técnico/a, por el sistema de concurso-oposición, en turno libre.\n\n"
    "El plazo de presentación de solicitudes será de veinte días hábiles a contar desde el "
    "siguiente al de la publicación de esta resolución en el «Boletín Oficial del Estado».")
CAMBIO = (
    "En la página 157554, donde dice: «Resolución de 12 de noviembre de 2026, del Ayuntamiento de "
    "Armilla (Granada), referente a la convocatoria para proveer varias plazas», debe decir: "
    "«Resolución de 12 de noviembre de 2026, del Ayuntamiento de Atarfe (Granada), referente a la "
    "convocatoria para proveer varias plazas».")
NUEVO_PLAZO = (
    "Se abre un nuevo plazo de presentación de instancias, exclusivamente para las plazas o puestos "
    "objeto de esta corrección, de veinte días hábiles a partir del siguiente a la publicación de "
    "la presente resolución en el «Boletín Oficial del Estado».")
CITA = "Advertido error en la inserción de la Resolución (BOE-A-2026-24341), se rectifica:"


def _correccion(*parrafos: str, titulo: str = "de corrección de errores", anteriores=(),
                fecha: date = date(2026, 11, 25)) -> dict:
    return corr.interpretar(
        {"boe_id": "BOE-A-2026-24766", "titulo": titulo, "texto": "\n\n".join(parrafos),
         "anteriores": [{"boe_id": i, "texto": t} for i, t in anteriores],
         "url_html": "https://www.boe.es/diario_boe/txt.php?id=BOE-A-2026-24766"}, fecha)


def _ficha(correcciones, texto=TEXTO, titulo=TITULO, base=date(2026, 12, 21)):
    item = {"boe_id": "BOE-A-2026-24341", "titulo": titulo, "departamento": "ADMINISTRACIÓN LOCAL"}
    ficha = bc.registro_corregido(item, {"texto": texto}, date(2026, 11, 20), correcciones)
    return refresh_states(ficha, base)


@pytest.mark.parametrize(("titulo", "si"), [
    ("Resolución, del Ayuntamiento de Atarfe (Granada), de corrección de errores de la de 12 de "
     "noviembre de 2026, referente a la convocatoria para proveer varias plazas.", True),
    ("Resolución, de la Universidad de Zaragoza, por la que se publica la rectificación del "
     "proceso selectivo para ingreso en la Escala de Técnicos Superiores de Idiomas.", True),
    ("Resolución, del Ayuntamiento de Moraleja (Cáceres), que deja sin efecto la de 14 de "
     "septiembre de 2026, referente a la convocatoria para proveer una plaza.", True),
    ("Resolución, de la Subsecretaría, por la que se corrigen errores en la relación definitiva de "
     "personas admitidas y excluidas del proceso selectivo.", False),
    ("Resolución, por la que se modifica la composición del órgano de selección del proceso "
     "selectivo para ingreso en la Escala Auxiliar.", False),
    ("Acuerdo por el que se corrigen errores en el que convoca concurso para la provisión de "
     "puestos de trabajo.", False),
    (TITULO, False),
])
def test_es_correccion(titulo, si):
    assert corr.es_correccion({"titulo": titulo}) is si


def test_corrige_el_ayuntamiento_y_reabre_el_plazo():
    """El caso real: salía Armilla y cierre el 21/12; es Atarfe y cierra el 24/12."""
    antes = _ficha([])
    assert (antes["organismo"], antes["cierre"]) == ("Ayuntamiento de Armilla", "2026-12-21")
    ficha = _ficha([_correccion(CITA, CAMBIO, NUEVO_PLAZO)])
    assert (ficha["organismo"], ficha["cierre"]) == ("Ayuntamiento de Atarfe", "2026-12-24")
    assert len(ficha["plazos"]) == 1  # cambia toda la convocatoria: el plazo antiguo no vale
    nota = ficha["observaciones"]
    assert "25/11/2026 (BOE-A-2026-24766) que cambia «Ayuntamiento de Armilla" in nota
    assert "por «Ayuntamiento de Atarfe" in nota and "y abre un nuevo plazo" in nota
    assert "vale para todas sus plazas" in nota  # un opositor no duda de si le afecta
    assert ficha["disposiciones"][0]["mas_informacion"].endswith("BOE-A-2026-24766")


def test_si_solo_afecta_a_algunas_plazas_conserva_el_plazo_anterior():
    ficha = _ficha([_correccion(CITA, NUEVO_PLAZO)], base=date(2026, 12, 1))
    assert [p["fin"] for p in ficha["plazos"]] == ["2026-12-21", "2026-12-24"]
    assert ficha["cierre"] == "2026-12-21"  # la prudente mientras siga abierta
    assert refresh_states(ficha, date(2026, 12, 22))["cierre"] == "2026-12-24"


def test_corrige_las_plazas_y_no_toca_textos_ambiguos():
    cambio = "Donde dice: «Una plaza de Técnico/a», debe decir: «Dos plazas de Técnico/a»."
    assert _ficha([_correccion(CITA, cambio)])["plazas"]["convocadas"] == 3
    # «sistema de concurso» no es «sistema de concurso-oposición»; lo repetido no se cambia.
    assert corr.corregir(TEXTO, [_correccion("Donde dice: «concurso», debe decir: «oposición».")]) == TEXTO
    assert corr.corregir(TEXTO, [_correccion("Donde dice: «Una plaza», debe decir: «Dos plazas».")]) == TEXTO


def test_original_por_el_analisis_del_boe_y_citas_contradictorias():
    assert _correccion("Sin cita.", anteriores=[("BOE-A-2026-1", "")])["originales"] == ["BOE-A-2026-1"]
    dudosa = _correccion("Se deja sin efecto el anuncio (BOE-A-2026-22116).", CAMBIO,
                         titulo="que deja sin efecto la de 14 de octubre",
                         anteriores=[("BOE-A-2026-22117", "")])
    assert dudosa["dudosa"] and dudosa["originales"] == ["BOE-A-2026-22116", "BOE-A-2026-22117"]
    assert not corr.anulada([dudosa])
    ficha = _ficha([dudosa])
    assert ficha["organismo"] == "Ayuntamiento de Armilla"
    assert "no está claro a qué anuncio se refiere" in ficha["observaciones"]


def test_ampliacion_sin_fecha_no_se_inventa():
    ficha = _ficha([_correccion("Texto.", anteriores=[
        ("BOE-A-2026-24341", "y AMPLÍA el plazo de presentación de instancias")])])
    assert [p["fin"] for p in ficha["plazos"]] == ["2026-12-21"]
    assert "la fecha nueva hay que mirarla" in ficha["observaciones"]


def _xml(boe_id, titulo, texto, fecha, anterior=None):
    ps = "".join(f"<p>{p}</p>" for p in texto.split("\n\n"))
    ant = (f"<analisis><referencias><anteriores><anterior referencia='{anterior}'><palabra>CORRIGE"
           "</palabra><texto>x</texto></anterior></anteriores></referencias></analisis>") if anterior else ""
    return (f"<documento><metadatos><identificador>{boe_id}</identificador><departamento>"
            f"Administración Local</departamento><fecha_publicacion>{fecha}</fecha_publicacion>"
            f"<titulo>{titulo}</titulo></metadatos>{ant}<texto>{ps}</texto></documento>").encode()


def test_sincronizar_aplica_anula_y_recupera(tmp_path):
    una = "Una plaza de Peón. \n\nEl plazo será de veinte días naturales."
    conv = "Resolución, del Ayuntamiento de {} (Granada), referente a la convocatoria para proveer una plaza."
    fix = "Resolución, del Ayuntamiento de {} (Granada), de corrección de errores, referente a la convocatoria para proveer una plaza."
    docs = {
        "BOE-A-2026-10": _xml("BOE-A-2026-10", conv.format("Uno"), una, "20261201"),
        "BOE-A-2026-11": _xml("BOE-A-2026-11", conv.format("Dos"), una, "20261201"),
        # Fuera de los días leídos: solo se llega a ella por su corrección.
        "BOE-A-2026-5": _xml("BOE-A-2026-5", conv.format("Tres"), una, "20260601"),
        "BOE-A-2026-20": _xml("BOE-A-2026-20", fix.format("Uno"), NUEVO_PLAZO, "20261202", "BOE-A-2026-10"),
        "BOE-A-2026-21": _xml("BOE-A-2026-21", "Resolución que deja sin efecto la convocatoria", "Se "
                              "deja sin efecto (BOE-A-2026-11).", "20261202"),
        "BOE-A-2026-22": _xml("BOE-A-2026-22", fix.format("Tres"), "Error en (BOE-A-2026-5).\n\n" + NUEVO_PLAZO, "20261202"),
    }
    dias = {
        "20261201": [("BOE-A-2026-10", conv.format("Uno")), ("BOE-A-2026-11", conv.format("Dos"))],
        "20261202": [("BOE-A-2026-20", fix.format("Uno")),
                     ("BOE-A-2026-21", "Resolución que deja sin efecto la convocatoria para proveer una plaza"),
                     ("BOE-A-2026-22", fix.format("Tres"))],
    }

    def handler(request):
        url = str(request.url)
        dia = url[-8:]
        if "/sumario/" not in url:
            return httpx.Response(200, content=docs[url.split("id=")[-1]])
        if dia not in dias:
            return httpx.Response(404, content=b"{}")
        items = [{"identificador": i, "titulo": t} for i, t in dias[dia]]
        return httpx.Response(200, content=json.dumps({"status": {"code": "200"}, "data": {"sumario": {
            "diario": [{"metadatos": {"fecha_publicacion": dia}, "seccion": [{"codigo": "2B",
                "departamento": [{"nombre": "ADMINISTRACIÓN LOCAL", "epigrafe": [{"nombre": "P", "item": items}]}]}]}]}}}).encode())

    set_default_transport(httpx.MockTransport(handler))
    try:
        correcciones: dict = {}
        registros, avisos = bc.sincronizar(
            Fetcher(Cache(tmp_path), pacing=0), date(2026, 12, 1), date(2026, 12, 2), set(),
            correcciones=correcciones)
    finally:
        set_default_transport(None)
    assert avisos == []
    por_ref = {r["referencia"]: refresh_states(r, date(2026, 12, 21)) for r in registros}
    assert sorted(por_ref) == ["BOE-A-2026-10", "BOE-A-2026-5"]  # la 11 se dejó sin efecto
    assert por_ref["BOE-A-2026-5"]["fecha_publicacion"] == "2026-06-01"
    assert por_ref["BOE-A-2026-5"]["estado"] == "abierto"
    assert por_ref["BOE-A-2026-10"]["cierre"] == "2027-01-04"
    assert set(correcciones) == {"BOE-A-2026-10", "BOE-A-2026-11", "BOE-A-2026-5"}


# --- reaperturas y títulos ----------------------------------------------------------------------

@pytest.mark.parametrize(("texto", "organismo", "titulo"), [
    ("Una plaza de Agente de la Policía Local, en turno libre.", "Orellana", "Agente de la Policía Local"),
    ("Una plaza de Peón, en turno libre.\n\nUna plaza de Conserje, en turno libre.", "Orellana",
     "Reapertura para algunas de estas plazas: Peón; Conserje"),
    ("Una plaza de Peón, en turno libre.", "Lucena", "Resolución"),  # el BOE cita la de otro ayuntamiento
])
def test_reapertura_toma_el_puesto_de_la_original(monkeypatch, texto, organismo, titulo):
    doc = {"texto": "Se ha publicado (BOE-A-2026-8518) la Resolución.\n\n" + NUEVO_PLAZO}
    ficha = bc.registro({"boe_id": "BOE-A-2026-24350", "departamento": "ADMINISTRACIÓN LOCAL", "titulo":
                         "Resolución, del Ayuntamiento de Orellana (Badajoz), referente a la "
                         "convocatoria para proveer una plaza."}, doc, date(2026, 11, 20))
    monkeypatch.setattr(boe, "fetch_document", lambda f, i: {
        "texto": texto, "titulo": f"Resolución, del Ayuntamiento de {organismo} (Badajoz), referente a la x"})
    bc.completar_reapertura(ficha, doc, None)  # type: ignore[arg-type]
    assert ficha["titulo"].startswith(titulo)


@pytest.mark.parametrize(("texto", "laboral"), [
    ("Una plaza de Pintor de la plantilla de personal laboral fijo, en turno libre.\n\n"
     "Una plaza de Peón de la plantilla de personal laboral fijo, en turno libre.", True),
    ("Una plaza de Pintor de la plantilla de personal laboral fijo, en turno libre.\n\n"
     "Una plaza de Conserje, en turno libre.", None),
])
def test_reapertura_de_varias_plazas_dice_si_todas_son_laborales(monkeypatch, texto, laboral):
    doc = {"texto": "Se ha publicado (BOE-A-2026-8518) la Resolución.\n\n" + NUEVO_PLAZO}
    titulo = ("Resolución, del Ayuntamiento de Orellana (Badajoz), referente a la convocatoria "
              "para proveer varias plazas.")
    ficha = bc.registro({"boe_id": "BOE-A-2026-24350", "departamento": "ADMINISTRACIÓN LOCAL",
                         "titulo": titulo}, doc, date(2026, 11, 20))
    monkeypatch.setattr(boe, "fetch_document", lambda f, i: {"texto": texto, "titulo": titulo})
    bc.completar_reapertura(ficha, doc, None)  # type: ignore[arg-type]
    assert ficha["raw"].get("laboral") is laboral


@pytest.mark.parametrize(("titulo", "texto", "esperado"), [
    ("por la que se convoca el proceso selectivo para ingreso, por promoción interna, a la condición "
     "de personal estatutario fijo en plazas de las categorías de Trabajador/a Social y de "
     "Titulado/a Administrativo en la Red Sanitaria Militar.", "", "Trabajador/a Social y Titulado/a Administrativo"),
    ("por la que se convocan procesos selectivos para el ingreso y el acceso en Cuerpos de la "
     "Administración General del Estado, y se encarga su realización a la Comisión.", "",
     "Cuerpos de la Administración General del Estado"),
    ("por la que se convoca proceso selectivo, por el sistema general de acceso libre, para la "
     "provisión de plaza de personal laboral fijo.", "una (1) plaza en el puesto de Oficial de "
     "Primera de Oficios (servicios), encuadrado en el nivel D-2.", "Oficial de Primera de Oficios (servicios)"),
    ("por la que se convoca proceso selectivo para la provisión, con reserva de plazas para personas "
     "con discapacidad, de plazas de personal laboral del Grupo IVA.", "", "Personal laboral del Grupo IVA"),
])
def test_titulo_dice_el_puesto(titulo, texto, esperado):
    assert bc._titulo({"titulo": f"Resolución, de la Subsecretaría, {titulo}"}, [], texto) == esperado


def test_titulo_largo_no_corta_palabras():
    corto = bc._recorta("Peón de obras; " * 40)
    assert len(corto) <= 300 and corto.endswith("obras…")


def test_cuerpos_de_una_convocatoria_conjunta():
    tablas = [{"cabecera": ["Cuerpo/Escala", "Subgrupo", "Anexo"], "filas": [
        ["Cuerpo General Auxiliar (ingreso libre).", "C2", "I"],
        ["Cuerpo General Auxiliar (promoción interna).", "C2", "II"],
        ["Cuerpo General Administrativo (ingreso libre).", "C1", "III"]]},
        {"cabecera": ["Tema", "Total"], "filas": [["x", "1"]]}]
    assert bc.cuerpos_de_tablas(tablas) == ["Cuerpo General Auxiliar", "Cuerpo General Administrativo"]


# --- lugares ------------------------------------------------------------------------------------

def test_lugares_distingue_provincia_y_comunidad():
    lugares = geografia.lugares()
    assert lugares["leon"] == {"provincia": "LEÓN"}
    assert lugares["valencia"] == {"provincia": "VALENCIA"}
    assert lugares["comunidad valenciana"] == {"comunidad": "COMUNITAT VALENCIANA"}
    assert lugares["euskadi"] == {"comunidad": "PAÍS VASCO"}
    assert lugares["vizcaya"] == {"provincia": "BIZKAIA"}
    assert lugares["madrid"] == {"comunidad": "MADRID, COMUNIDAD DE"}
    assert lugares["mallorca"]["isla"] == "Mallorca"
    assert "vitoria" not in lugares  # las ciudades se buscan por el organismo


def test_lugares_de_los_tests_de_la_web_al_dia():
    """Los tests de la web usan una copia de ``lugares()``. Para regenerarla:
    ``./scripts/lugares-web.sh``."""
    ruta = Path(__file__).parents[1] / "web" / "tests" / "lugares.json"
    assert json.loads(ruta.read_text(encoding="utf-8")) == geografia.lugares()
