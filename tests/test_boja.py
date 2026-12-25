"""Boletín Oficial de la Junta de Andalucía: anuncios inventados con la estructura de los reales, sin red."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from oposiciones import web
from oposiciones.cache import Cache
from oposiciones.errors import ApiChangedError
from oposiciones.http import Fetcher
from oposiciones.normalize import fuente_de
from oposiciones.plazos import PLAZO_ESTIMADO
from oposiciones.providers import boja

JUNTA = "Consejería de Industria, Energía e Innovación"
FACULTATIVO = (
    "Resolución de 6 de octubre de 2026, de la Dirección General de Recursos Humanos y Función Pública, por la que se convocan procesos "
    "selectivos de acceso libre para ingreso en diferentes especialidades del Cuerpo Técnico Facultativo, en el ámbito de la "
    "Administración General de la Junta de Andalucía.")
SUPERIOR = FACULTATIVO.replace("Técnico Facultativo", "Superior de Administración")
LABORAL = (
    "Resolución de 6 de octubre de 2026, de la Dirección General de Recursos Humanos y Función Pública, por la que se convoca, por el "
    "sistema de concurso, proceso selectivo para el acceso a la condición de personal laboral fijo en las categorías profesionales del Grupo IV.")
AGENCIA = (
    "Acuerdo de 6 de octubre de 2026, de la Agencia Pública de Puertos de Andalucía, por el que se anuncia convocatoria pública de dos "
    "plazas fijas de Portuario/a para Adra (Almería).")
PLAZO = (
    "3. El plazo de presentación de solicitudes será de diez días hábiles, contados a partir del día siguiente al de la publicación de esta "
    "convocatoria en el Boletín Oficial de la Junta de Andalucía, e irán dirigidas a la Dirección General de Recursos Humanos.")
CABECERA = ["CÓDIGO", "ESPECIALIDAD", "TOTAL PLAZAS", "TURNO GENERAL", "CUPO DISCAPACIDAD", "ANEXO", "TASA (€)"]
TABLA = [CABECERA, ["GENERAL", "ENFERMEDAD MENTAL"],
         ["A2.2007", "ENFERMERÍA", "5", "5", "-", "–", "I.A", "31,30"], ["A22010", "TRABAJO SOCIAL", "56", "52", "3", "1", "I.B", "31,30"]]
CUERPO = [["CUERPO Y ESPECIALIDAD", *CABECERA[2:]], *TABLA[1:2], ["B1.2000", "CUERPO TÉCNICO DE GESTIÓN, ESP. INFORMÁTICA", "20", "19", "1", "II", "23,70"]]
CATEGORIAS = [["CATEGORÍAS", "TOTAL", "TURNO LIBRE", "DISCAPACIDAD GENERAL", "ENFERMEDAD MENTAL"], ["CONDUCTOR/A", "1.037", "1.033", "3", "1"]]
ANEXO = [
    "I.A CUERPO TÉCNICO FACULTATIVO. ESPECIALIDAD ENFERMERÍA Código: A2.2007. Titulación de acceso: Grado en Enfermería. Comisión de selección:",
    "Presidenta: Nombre Inventado Uno.",
    "I.B CUERPO TÉCNICO FACULTATIVO. ESPECIALIDAD TRABAJO SOCIAL Código: A2.2010. Titulación de acceso: Grado en Trabajo Social. Comisión de selección:",
]


def acto(n=26, titulo=FACULTATIVO, bloques=(), publicado=date(2026, 12, 11), dispuesto=date(2026, 10, 6), organismo=JUNTA, numero=238):
    return {"id": f"disposition.{publicado.year}.{numero}.{n}", "titulo": titulo, "organismo": organismo, "publicado": publicado,
            "dispuesto": dispuesto, "seccion": "2. Autoridades y personal", "bloques": list(bloques)}


def fichas(*bloques, **cambios):
    return [f for f, _ in boja.fichas_de(acto(bloques=bloques, **cambios))]


def item(n=26, titulo=FACULTATIVO, organismo=JUNTA, dia="11/12/2026", numero=238):
    return {"id": f"disposition.2026.{numero}.{n}", "date": dia, "summaryNoHtml": titulo, "organisation": organismo,
            "titleSec": "2. Autoridades y personal"}


def lista(*items) -> bytes:
    return json.dumps({"total_hits": len(items), "results": list(items)}).encode()


def texto(*bloques, dispuesto="2026-10-06T00:00:00Z") -> bytes:
    cuerpo = "".join(
        f"<p styleClass=x>{b}</p>" if isinstance(b, str)
        else "<table>" + "".join(f"<tr>{''.join(f'<td>{c}</td>' for c in fila)}</tr>" for fila in b) + "</table>" for b in bloques)
    return json.dumps({"results": [{"body": cuerpo, "dateDispositionUTC": dispuesto}]}).encode()


def test_una_ficha_por_especialidad_con_grupo_titulacion_y_tasa():
    leidas = boja.fichas_de(acto(bloques=[PLAZO, TABLA, *ANEXO]))
    enfermeria, social = (f for f, _ in leidas)
    assert [enfermeria["referencia"], social["referencia"]] == ["BOJA-2026-238-26-1", "BOJA-2026-238-26-2"]
    assert (social["titulo"], social["grupo_codigo"], social["via"]) == ("Trabajo social", "A2", "Acceso libre")
    assert social["plazas"] == {"convocadas": 56, "libres": 52, "internas": 0, "discapacidad_general": 4, "discapacidad_intelectual": 0}
    # Una tabla escribe «A22010» y el anexo «A2.2010».
    assert social["titulacion"] == "Grado en Trabajo Social."
    assert leidas[1][1]["extraido"]["tasa"]["valor"] == 31.3
    assert enfermeria["enlaces"]["info"] == "https://www.juntadeandalucia.es/boja/2026/238/26"
    assert "Inventado" not in json.dumps([f for f, _ in leidas], ensure_ascii=False)


def test_el_nombre_lleva_el_cuerpo_aunque_vaya_en_la_cabecera():
    assert fichas(PLAZO, CUERPO)[0]["titulo"] == "Cuerpo técnico de gestión, especialidad informática"
    assert fichas(PLAZO, CUERPO)[0]["grupo_codigo"] == "B"
    con_cuerpo = [["CUERPO TÉCNICO FACULTATIVO"], *TABLA]
    con_cuerpo[0] += CABECERA[1:]
    assert fichas(PLAZO, con_cuerpo)[0]["titulo"] == "Cuerpo técnico facultativo, especialidad Enfermería"


def test_personal_laboral_sin_sumar_las_plazas_adicionales():
    titulaciones = [["CATEGORÍAS", "TITULACIÓN"], ["CONDUCTOR/A", "Graduado en ESO."]]
    ficha, = fichas(PLAZO, "ANEXO III.1. PLAZAS CONVOCADAS", CATEGORIAS, "ANEXO III.2. PLAZAS ADICIONALES", CATEGORIAS, titulaciones, titulo=LABORAL)
    assert (ficha["titulo"], ficha["plazas"]["convocadas"], ficha["plazas"]["libres"]) == ("Conductor/a", 1037, 1033)
    assert ficha["raw"]["laboral"] and ficha["grupo_codigo"] is None and ficha["titulacion"] == "Graduado en ESO."


def test_promocion_interna_y_discapacidad_intelectual():
    interna, = fichas(PLAZO, CATEGORIAS, "- Conductor/a: Carnet y ESO.", titulo=LABORAL + " mediante concurso de promoción")
    assert (interna["via"], interna["plazas"]["libres"], interna["plazas"]["internas"]) == ("Promoción interna", 0, 1033)
    assert interna["titulacion"] == "Carnet y ESO."
    reservada, = fichas(PLAZO, [CATEGORIAS[0][:2], ["CONDUCTOR/A", "17"]], titulo=LABORAL + " Reservadas a personas con discapacidad intelectual")
    assert reservada["plazas"]["discapacidad_intelectual"] == 17 and reservada["requisitos"]


def test_puestos_con_reserva_en_otra_tabla():
    cabecera = ["PUESTO", "NÚMERO DE PUESTOS"]
    leidas = fichas(PLAZO, [cabecera, ["B.F. Conductor/a", "51"], ["Teleoperador/a", "3"], ["TOTAL", "54"]],
                    "Se reservan para personas con discapacidad:", [cabecera, ["Teleoperador/a", "3"]], titulo=LABORAL)
    assert [(f["titulo"], f["plazas"]["convocadas"], f["plazas"]["discapacidad_general"]) for f in leidas] == [
        ("Bombero/a forestal, Conductor/a", 51, None), ("Teleoperador/a", 3, 3)]


def test_una_agencia_con_un_solo_puesto():
    ficha, = fichas("4. Plazo de presentación: Diez días hábiles contados a partir del siguiente al de la presente publicación en el BOJA.",
                    "a) Estar en posesión del título de Bachiller. Se acredita con copia.", titulo=AGENCIA)
    assert ficha["referencia"] == "BOJA-2026-238-26"
    assert (ficha["titulo"], ficha["organismo"]) == ("Portuario/a para Adra (Almería)", "Agencia Pública de Puertos de Andalucía")
    assert ficha["plazas"]["convocadas"] == 2 and ficha["titulacion"] == "Título de Bachiller."


@pytest.mark.parametrize("lineas, esperada", [
    (["- Grado en Informática.", "- Máster en Software."], "Una de estas: Grado en Informática; Máster en Software."),
    ([], ""),
    (["- " + "a" * 300, "- " + "b" * 300], f"Una de estas: {'a' * 300}; y otras."),
])
def test_titulacion_en_una_lista(lineas, esperada):
    assert boja.titulacion(["Estar en posesión de una de las siguientes titulaciones universitarias:", *lineas, "Otra cosa."]) == esperada
    # Con varios puestos, la lista puede ser de uno solo.
    assert boja.titulacion(["Estar en posesión de una de las siguientes titulaciones:", *lineas], un_puesto=False) == ""


def test_dos_puestos_distintos_en_el_titulo():
    titulo = ("Disposición de 6 de octubre de 2026, por la que se convoca proceso de selección para cubrir con carácter indefinido un puesto de "
              "trabajo de Recepción y dos puestos de trabajo de Técnico/a.")
    assert [(f["titulo"], f["plazas"]["convocadas"]) for f in fichas(PLAZO, titulo=titulo)] == [("Recepción", 1), ("Técnico/a", 2)]


def test_lo_reservado_a_la_plantilla_no_sale():
    assert fichas(PLAZO, "Este proceso selectivo está reservado al personal de la Agencia.", titulo=AGENCIA) == []


@pytest.mark.parametrize("frases, cierre", [
    ([PLAZO], "2026-12-28"),
    (["Plazo: 10 días hábiles contados desde el día siguiente a la publicación de las bases en el Boletín Oficial de la Junta de Andalucía."], "2026-12-28"),
    (["El plazo de presentación de solicitudes es de treinta días naturales, a partir del siguiente al de la publicación en el BOJA."], "2027-01-10"),
    (["El plazo para presentar solicitudes será de un mes, comenzando el día 17 de diciembre de 2026, hasta el día 2 de enero de 2027."], "2027-01-02"),
    (["Las solicitudes se dirigirán al Excmo. Sr. Presidente, en el plazo de diez días hábiles desde la publicación en el BOJA."], "2026-12-28"),
])
def test_plazos_que_cuentan_desde_el_boja(frases, cierre):
    plazos, frase = boja.plazo(["Plazo de cinco días hábiles para subsanar la solicitud desde la publicación en el BOJA.", *frases], date(2026, 12, 11))
    assert (plazos[0]["fin"], frase) == (cierre, None)


def test_si_cuenta_desde_otra_web_no_se_inventa_el_cierre():
    frase = "La presentación de solicitudes será en el plazo de 10 días hábiles desde que se publique la convocatoria en el Portal de Transparencia."
    assert boja.plazo([frase], date(2026, 12, 11)) == ([], frase)
    assert boja.plazo(["Nada."], date(2026, 12, 11)) == ([], None)


@pytest.mark.parametrize("titulo, entra", [
    (FACULTATIVO, True), (LABORAL, True), (AGENCIA, True),
    ("Resolución por la que se convoca la cobertura de un puesto de Jefe/a de Equipo como Encargo Complementario de Funciones.", False),
    ("Resolución por la que se anuncia convocatoria para la cobertura de un puesto de Médica para la Jefatura de Atención Social.", True),
    ("Resolución por la que se aprueba la relación de aspirantes del proceso selectivo que se convoca.", False),
    ("Resolución por la que se anuncia convocatoria para cubrir un puesto directivo de personal fijo.", False),
    ("Corrección de errata de la Resolución por la que se convoca proceso selectivo de acceso libre.", False),
    ("Resolución por la que se efectúa convocatoria de traslado/promoción para cubrir mediante contrato indefinido una plaza.", False),
])
def test_que_es_una_convocatoria(titulo, entra):
    assert boja.es_convocatoria(titulo) is entra


def cambio(titulo=FACULTATIVO, *parrafos, verbo="Corrección de errores de la "):
    return acto(1, verbo + titulo, parrafos, publicado=date(2026, 12, 18), numero=243)


def test_una_correccion_solo_toca_a_la_suya():
    # Las dos se firmaron el mismo día y se llaman casi igual.
    originales = [acto(26, bloques=[PLAZO, TABLA]), acto(27, SUPERIOR, [PLAZO, TABLA])]
    leidas, _, avisos = boja.construir([*originales, cambio(FACULTATIVO, "Donde dice «5 de reserva», debe decir «10 de reserva».")])
    assert not avisos
    assert ["BOJA-2026-243-1" in f["observaciones"] for f in leidas] == [True, True, False, False]
    assert leidas[0]["plazas"]["convocadas"] == 5 and leidas[0]["disposiciones"][0]["fuente"] == "BOJA"


def test_ampliacion_plazo_nuevo_plazas_y_sin_efecto():
    base = acto(bloques=[PLAZO, TABLA])
    def tras(*parrafos, verbo="Resolución por la que se amplía el plazo de la "):
        return boja.construir([base, cambio(FACULTATIVO, *parrafos, verbo=verbo)])[0]
    assert tras("Ampliar en un día hábil el plazo de presentación de solicitudes.")[0]["plazos"][0]["fin"] == "2026-12-29"
    # Si dice la fecha, vale esa: cuenta los festivos de Andalucía.
    con_fecha = tras("Ampliar en un día hábil el plazo de presentación de solicitudes.",
                     "El plazo de presentación de solicitudes finalizará el día 30 de diciembre de 2026, inclusive.")[0]["plazos"][0]
    assert (con_fecha["inicio"], con_fecha["fin"], con_fecha["plazo_id"]) == ("2026-12-12", "2026-12-30", "boja-plazo")
    nuevo = tras("Se abre un nuevo plazo. " + PLAZO)[0]
    assert nuevo["raw"]["plazo_reabierto"] and nuevo["plazos"][0]["inicio"] == "2026-12-19"
    assert tras("Donde dice 5 plazas, debe decir 6 plazas.")[0]["plazas"]["convocadas"] is None
    assert tras("Uno.", verbo="Resolución por la que se deja sin efecto la ") == []
    assert tras("Se cambia la composición de la comisión de selección.")[0]["observaciones"] == ""


def test_un_anuncio_raro_no_tumba_el_resto():
    raro = acto(9, bloques=[PLAZO, [[]]])
    leidas, analisis, avisos = boja.construir([raro, acto(bloques=[PLAZO, TABLA])])
    assert len(leidas) == len(analisis) >= 2 and len(avisos) <= 1


def test_lectura_de_la_api():
    assert boja.parse_calendario(b'{"rows":[[238,"11/12/2026"],[5,"11/12/2026"],[1,"02/01/2026"]]}') == [date(2026, 1, 2), date(2026, 12, 11)]
    leido = boja.parse_texto(texto("Uno &amp; dos", [["A", "B"]]))
    assert leido == {"bloques": ["Uno & dos", [["A", "B"]]], "dispuesto": date(2026, 10, 6)}
    for funcion in (boja.parse_calendario, boja.parse_titulos, boja.parse_texto):
        for malo in (b"<html>", b"{}", b"[]"):
            with pytest.raises(ApiChangedError):
                funcion(malo)
    with pytest.raises(ApiChangedError):
        boja.parse_titulos(lista(item() | {"id": "otra-cosa"}))


def servidor(tmp_path, fallan=()):
    pedidas = []
    textos = {"disposition.2026.238.26": texto(PLAZO, TABLA, *ANEXO)}

    def responder(peticion: httpx.Request) -> httpx.Response:
        url = str(peticion.url)
        pedidas.append(url)
        if any(f in url for f in fallan):
            return httpx.Response(404)
        if "calendar" in url:
            return httpx.Response(200, content=b'{"rows":[[238,"11/12/2026"],[239,"14/12/2026"],[1,"02/01/2026"]]}' if "2026" in url else b'{"rows":[]}')
        if "search" in url:
            return httpx.Response(200, content=lista(item(), item(3, organismo="Universidades"), item(4, "Resolución por la que se nombra."))
                                  if "date_from=2026-12-11" in url else lista())
        return httpx.Response(200, content=textos[url.rsplit("/", 1)[1]])

    return Fetcher(Cache(tmp_path), pacing=0, transport=httpx.MockTransport(responder)), pedidas


def test_sincronizar_solo_pide_los_dias_con_boletin_y_las_convocatorias(tmp_path):
    fetcher, pedidas = servidor(tmp_path)
    leidas, analisis, avisos = boja.sincronizar(fetcher, date(2026, 12, 1), date(2027, 1, 4))
    assert len(leidas) == len(analisis) == 2 and avisos == []
    assert sum("calendar" in u for u in pedidas) == 2 and sum("search" in u for u in pedidas) == 2
    assert [u.rsplit("/", 1)[1] for u in pedidas if "/disposition" in u] == ["disposition.2026.238.26"]


@pytest.mark.parametrize("falla", ["calendar?year=2026", "date_from=2026-12-11", "/disposition"])
def test_si_algo_falla_se_avisa_y_se_sigue(tmp_path, falla):
    fetcher, _ = servidor(tmp_path, fallan=(falla,))
    leidas, _, avisos = boja.sincronizar(fetcher, date(2026, 12, 1), date(2026, 12, 20))
    assert leidas == [] and len(avisos) == 1 and avisos[0].startswith("BOJA: ")


def test_lo_que_se_publica():
    ficha, = fichas(PLAZO, titulo=AGENCIA)
    assert ficha["plazos"][0]["plazo_id"] == PLAZO_ESTIMADO
    assert fuente_de(ficha["referencia"]) == "BOJA"
    assert any("(BOJA)" in a["nombre"] and "CC BY 4.0" in a["cita"] for a in web.ATRIBUCION)
