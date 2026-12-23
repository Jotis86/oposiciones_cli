"""Grupo que fijan las leyes autonómicas, el título de la profesión o la tasa de examen."""

from __future__ import annotations

from datetime import date

import pytest

from oposiciones.providers import boe_convocatorias as bc
from oposiciones.providers import grupos
from oposiciones.providers.pdf import analyze_text
from oposiciones.web import analisis_publico, ficha

POLICIA = "Policía Local y sus auxiliares"


@pytest.mark.parametrize(
    ("puesto", "comunidad", "clase", "grupo"),
    [
        ("Agente de la Policía Local", "CATALUÑA", POLICIA, "C1"),
        ("Caporal/a de la Policia local", "CATALUÑA", POLICIA, "C1"),
        ("Cabo en la Guardia Urbana", "CATALUÑA", POLICIA, "C1"),
        # La misma categoría cambia de grupo según la comunidad.
        ("Oficial de Policía Local", "MADRID, COMUNIDAD DE", POLICIA, "C1"),
        ("Oficial de Policía Local", "COMUNITAT VALENCIANA", POLICIA, "B"),
        ("Subinspector o Subinspectora", "ANDALUCÍA", POLICIA, "A2"),
        ("Subinspector/a de Policía Local", "MURCIA, REGIÓN DE", None, "B"),
        ("Subinspector/a de Policía Local", "ASTURIAS, PRINCIPADO DE", POLICIA, "C1"),
        ("Comisario/a Principal de la Policía Municipal", "MADRID, COMUNIDAD DE", POLICIA, "A1"),
        ("Bombero/a", "COMUNITAT VALENCIANA", None, "C1"),
        ("Cabo", "CASTILLA Y LEÓN", "Servicio de extinción de incendios", "C1"),
        ("Oficial Técnico/a", "CASTILLA Y LEÓN", "Servicio de extinción de incendios", "A1"),
        ("Inspector/a de Bombero/a", "ANDALUCÍA", None, "B"),
    ],
)
def test_por_ley(puesto, comunidad, clase, grupo):
    encontrado = grupos.por_ley(puesto, comunidad, clase)
    assert encontrado is not None and encontrado[0] == grupo and encontrado[1]


@pytest.mark.parametrize(
    ("puesto", "comunidad", "clase"),
    [
        ("Agente Cívico/a", "CATALUÑA", POLICIA),
        ("Agente Local", "CATALUÑA", POLICIA),
        ("Auxiliar de Policía Local", "GALICIA", POLICIA),
        ("Policía Local", "NAVARRA, COMUNIDAD FORAL DE", POLICIA),
        ("Policía Local", None, POLICIA),
        ("Bombero/a", "CANARIAS", None),
        # La ley andaluza ya no tiene sargentos: podían ser A2 o C1.
        ("Sargentos/as de bomberos", "ANDALUCÍA", None),
        ("Oficial/a de Jardinería", "ANDALUCÍA", "Personal de oficios"),
    ],
)
def test_sin_ley_que_lo_fije(puesto, comunidad, clase):
    assert grupos.por_ley(puesto, comunidad, clase) is None


@pytest.mark.parametrize(
    ("puesto", "grupo"),
    [("Ingeniero/a Técnico/a Industrial", "A2"), ("Arquitecto/a Técnico/a", "A2"),
     ("Trabajador/a Social", "A2"), ("Médico/a de Salud Pública", "A1"), ("Arquitecto/a", "A1"),
     ("Ingeniero/a", None), ("Técnico/a de Participación Ciudadana", None)],
)
def test_por_titulo(puesto, grupo):
    assert grupos.por_titulo(puesto) == grupo


def _plaza(puesto: str, encuadre: str) -> str:
    return f"Se convoca:\n\nUna plaza de {puesto}, {encuadre}, por el sistema de oposición.\n\nFin."


GENERAL = "perteneciente a la escala de Administración General, subescala "


@pytest.mark.parametrize(
    ("puesto", "subescala", "grupo"),
    [("Auxiliar Administrativo/a", "Administrativa y clase Auxiliar", "C2"),
     ("Auxiliar Administrativo/a", "Administrativa/Auxiliar", "C2"),
     ("Administrativo/a", "Administrativa y clase Media", "C1"),
     ("Técnico/a de Administración General", "Administrativa y clase Superior", "A1"),
     ("Técnico/a medio/a de gestión", "Técnica y clase Media", "A2")],
)
def test_clase_y_subescala_mezcladas(puesto, subescala, grupo):
    deducido = bc.grupo_por_subescala(_plaza(puesto, GENERAL + subescala))
    assert deducido is not None and deducido["grupo"] == grupo


@pytest.mark.parametrize(
    ("texto", "interna", "esperado"),
    [
        ("La tasa será de 31,10 euros; familias numerosas, 15,55 euros.", False, ["A1"]),
        ("La tasa será de 11,67 euros; familias numerosas, 5,84 euros.", True, ["A2"]),
        ("La tasa para las categorías del subgrupo C2 será de 11,66 euros.\n"
         "La tasa para las categorías del grupo E será de 9,32 euros.", False, ["C2", "SIN"]),
        ("La tasa será de 51,87 euros.", False, []),
        ("Se abonarán 31,10 euros por dieta.", False, []),
    ],
)
def test_por_tasa(texto, interna, esperado):
    assert grupos.por_tasa(texto, interna) == esperado


def _registro(titulo: str, texto: str, departamento: str = "ADMINISTRACIÓN LOCAL"):
    item = {"boe_id": "BOE-A-2026-1", "titulo": titulo, "departamento": departamento}
    return bc.registro(item, {"texto": texto}, date(2026, 12, 1))


LOCAL = "Resolución de 1 de diciembre de 2026, del Ayuntamiento de Gandia (Valencia), referente a la " \
        "convocatoria para proveer una plaza."


def test_registro_con_grupo_por_ley():
    r = _registro(LOCAL, _plaza(
        "Oficial de Policía Local", "perteneciente a la escala de Administración Especial, "
        f"subescala Servicios especiales y clase {POLICIA}"))
    assert (r["grupo_codigo"], r["raw"]["grupo_origen"]) == ("B", "ley")
    assert "Ley 17/2017" in r["grupo"]


def test_registro_laboral_no_tiene_grupo():
    r = _registro(LOCAL, _plaza("Jardinero/a", "de la plantilla de personal laboral fijo"))
    assert r["grupo_codigo"] is None and r["raw"]["laboral"] is True
    assert "convenio" in r["grupo"]
    mixta = _plaza("Jardinero/a", "de la plantilla de personal laboral fijo") + "\n\n" + _plaza(
        "Conserje", "perteneciente a la escala de Administración Especial, subescala "
        "Servicios especiales y clase Personal de oficios")
    assert "laboral" not in _registro(LOCAL, mixta)["raw"]


def test_registro_estatal_por_tasa():
    titulo = ("Resolución de 1 de diciembre de 2026, de la Subsecretaría, por la que se convoca proceso "
              "selectivo para ingreso, por el sistema general de acceso libre, en el Cuerpo de Astrónomos.")
    r = _registro(titulo, "El importe de la tasa será de 31,10 euros.", "MINISTERIO DE TRANSPORTES")
    assert (r["grupo_codigo"], r["raw"]["grupo_origen"]) == ("A1", "tasa")


@pytest.mark.parametrize(
    ("puesto", "clase", "esperado"),
    [
        ("Cabo", "Servicio de extinción de incendios", grupos.BOMBEROS),
        ("Subinspector o Subinspectora", POLICIA, grupos.POLICIA_LOCAL),
        ("Jefe/a de Grupo del Servicio de Extinción de Incendios", None, grupos.BOMBEROS),
        ("Policía Local", None, grupos.POLICIA_LOCAL),
        ("Agente cívico", POLICIA, None),
        ("Auxiliar de movilidad", POLICIA, None),
        ("Cabo", None, None),
    ],
)
def test_servicio(puesto, clase, esperado):
    assert grupos.servicio(puesto, clase) == esperado


def test_registro_dice_el_servicio_y_se_puede_buscar():
    r = _registro(LOCAL, _plaza(
        "Cabo", "perteneciente a la escala de Administración Especial, "
        "subescala Servicios especiales y clase Servicio de extinción de incendios"))
    assert r["raw"]["servicios"] == [grupos.BOMBEROS]
    assert "bomberos" in r["search_text"]
    r["raw"]["plazo_reabierto"] = True
    publica = ficha(r)
    assert publica["servicios"] == [grupos.BOMBEROS] and publica["plazo_reabierto"] is True


VARIOS_GRUPOS = (
    "La tasa será de 11,66 euros para el sistema general de acceso libre y de 5,83 euros para el "
    "sistema de promoción interna; familias numerosas, 5,83 euros.\n"
    "La tasa será de 15,57 euros para el sistema general de acceso libre; familias numerosas, "
    "7,79 euros."
)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # 7,79 es la reducida del C1, no la de promoción interna.
        (VARIOS_GRUPOS, [("C2", 11.66, 5.83), ("C1", 15.57, None)]),
        ("La tasa del subgrupo C2 será de 5,83 euros; familias numerosas, 2,93 euros.\n"
         "La tasa del grupo E será de 4,66 euros.", [("SIN", None, 4.66), ("C2", None, 5.83)]),
        ("La tasa será de 31,10 euros; familias numerosas, 15,55 euros.", []),
    ],
)
def test_tasas_por_grupo(texto, esperado):
    assert [(t["grupo"], t["libre"], t["interna"]) for t in grupos.tasas_por_grupo(texto)] == esperado


def test_analizar_no_da_la_tasa_de_un_grupo_como_si_fuera_la_de_todos():
    tasa = analyze_text(VARIOS_GRUPOS, {"ambito": "NACIONAL"})["extraido"]["tasa"]
    assert tasa["valor"] is None and len(tasa["por_grupo"]) == 2
    assert analisis_publico({"extraido": {"tasa": tasa}})["tasa"]["por_grupo"][1]["libre"] == 15.57
    otra = "La tasa será de 12,00 euros para unas plazas y de 16,00 euros para otras."
    estatal = {"ambito": "NACIONAL", "raw": {"grupos": ["C1", "C2"]}}
    assert analyze_text(otra, estatal)["extraido"]["tasa"] is None
    assert analyze_text(otra, {"ambito": "LOCAL"})["extraido"]["tasa"]["valor"] == 12.0


ESTADO = "Resolución de 1 de diciembre de 2026, de la Subsecretaría, por la que se convoca proceso " \
         "selectivo para ingreso en el Cuerpo de Prueba."
TASA_C1 = "La tasa por derechos de examen será de 15,57 euros."


def test_la_tasa_del_estado_descarta_un_grupo_que_no_es_el_de_la_plaza():
    r = _registro(ESTADO, f"Quienes tengan un puesto del subgrupo C2.\n\n{TASA_C1}", "MINISTERIO")
    assert (r["grupo_codigo"], r["raw"]["grupo_origen"]) == ("C1", "tasa")
    # Si coinciden, sigue mandando lo que dice el anuncio.
    r = _registro(ESTADO, f"Plazas del subgrupo C1.\n\n{TASA_C1}", "MINISTERIO")
    assert (r["grupo_codigo"], r["raw"]["grupo_origen"]) == ("C1", "anuncio")


def test_plazas_laborales_que_solo_lo_dicen_en_el_texto():
    texto = ("La cobertura de dos plazas de oficial tercera, nivel 8, para personal laboral fijo "
             "acogido al Convenio Colectivo.\n\nLa tasa será de 11,66 euros.")
    r = _registro("Resolución por la que se convoca proceso selectivo de plazas de Oficial Tercera.",
                  texto, "MINISTERIO")
    assert r["grupo_codigo"] is None and r["raw"]["laboral"] is True
    # Un cuerpo de funcionarios sigue teniendo grupo aunque cite plazas laborales.
    assert _registro(ESTADO, texto, "MINISTERIO")["grupo_codigo"] == "C2"


def test_por_norma_habilitacion_nacional_y_estatutario():
    escala = "Escala de funcionarios de administración local con habilitación de carácter nacional"
    assert grupos.por_norma(escala, "") == ("A1", "Real Decreto 128/2018, art. 18")
    # Un puesto que solo menciona la habilitación no es de la escala.
    assert grupos.por_norma("Auxiliar de habilitación de carácter nacional", "") is None
    puesto = "Técnico/a Titulado Superior en Informática"
    encontrado = grupos.por_norma(puesto, "la condición de personal estatutario fijo")
    assert encontrado is not None and encontrado[0] == "A1"
    assert grupos.por_norma(puesto, "personal laboral fijo") is None


def test_ingeniero_con_titulo_superior_pero_no_ingeniero_a_secas():
    assert grupos.por_titulo("Ingeniero/a Industrial") == "A1"
    assert grupos.por_titulo("Ingeniero/a de Caminos, Canales y Puertos") == "A1"
    assert grupos.por_titulo("Ingeniero/a Técnico/a Industrial") == "A2"
    assert grupos.por_titulo("Ingeniero/a") is None


def test_bomberos_de_aragon_y_jefe_de_grupo_suboficial():
    oficial = grupos.por_ley("Oficial de Bomberos", "ARAGÓN")
    assert oficial == ("C1", "Ley 1/2013 de Aragón")
    jefe = "Jefe/a de Grupo - Suboficial - del Servicio de Extinción de Incendios"
    assert grupos.por_ley(jefe, "CASTILLA Y LEÓN") == ("A2", "Ley 4/2007 de Castilla y León")


def test_tasa_que_no_repite_la_palabra_tasa():
    texto = "Pago de las tasas\n\n4.13 Se deberá abonar 31,10 euros en el turno general."
    assert grupos.por_tasa(texto) == ["A1"]
