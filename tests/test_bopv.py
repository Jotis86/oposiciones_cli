"""Boletín Oficial del País Vasco: anuncios inventados con la estructura de los reales, sin red."""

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
from oposiciones.providers import bopv

DEPTO = "Gobernanza, Administración Digital y Autogobierno"
ORDEN = ("ORDEN de 16 de diciembre de 2026, de la Consejera, por la que se convocan procesos selectivos para el acceso "
         "a escalas de la Administración general de la Comunidad Autónoma de Euskadi.")
PLAZO = "El plazo de presentación de solicitudes se iniciará el 7 de enero de 2027 y finalizará el 3 de febrero de 2027."
OSAKI = ("RESOLUCIÓN 1/2026, de 20 de octubre, de la directora general de Osakidetza-Servicio vasco de salud, por la que se "
         "aprueban las bases específicas que han de regir el proceso selectivo para la adquisición del vínculo estatutario fijo en {} "
         "con destino en las organizaciones de servicios sanitarios de Osakidetza-Servicio vasco de salud.")
FUNCIONAL = OSAKI.format("la categoría de médico/a (puesto funcional de médico/a de familia) del grupo profesional de facultativos/as")


def anexo(numero: str, escala: str, *parrafos: str) -> list[str]:
    return [f"ANEXO {numero} BASES ESPECÍFICAS DE LA CONVOCATORIA DEL PROCESO SELECTIVO DE LA {escala.upper()}", *parrafos]


MEDIO = anexo(
    "I", "Escala de Medio Ambiente",
    "Se convocan 32 plazas de la Escala de Medio Ambiente del Cuerpo Superior Facultativo de la Administración general de la "
    "Comunidad Autónoma de Euskadi, todas ellas por el turno libre, de acuerdo con la siguiente distribución:",
    "a) Modalidad de acceso general: 31.", "Con exigencia de perfil lingüístico 3: 20.", "Sin exigencia de perfil lingüístico: 11.",
    "b) Modalidad de reserva para personas con discapacidad: 1.", "Requisitos de participación.",
    "La tasa por la inscripción es de 20,68 euros.",
)
VETERINARIA = anexo(
    "II", "Escala de Veterinaria",
    "Se convocan 10 plazas de la Escala de Veterinaria del Cuerpo Superior Facultativo de la Administración general de la "
    "Comunidad Autónoma de Euskadi, todas ellas por el turno libre y modalidad de acceso general, y con exigencia de perfil lingüístico 3.",
    "Requisitos de participación.",
)


def acto(numero=5421, titulo=ORDEN, parrafos=(), publicado=date(2026, 12, 22), dispuesto=date(2026, 12, 16), departamento=DEPTO):
    return {"referencia": f"BOPV-2026{numero:05}", "titulo": titulo, "departamento": departamento, "publicado": publicado,
            "dispuesto": dispuesto, "url": f"https://www.legegunea.euskadi.eus/x/{numero}", "parrafos": list(parrafos)}


def item(numero=5421, titulo=ORDEN, parrafos=(PLAZO, *MEDIO), **cambios):
    return {"name": titulo, "publishDate": "2026-12-21T23:00:00Z", "disposalDate": "2026-12-15T23:00:00Z", "numOrder": str(numero),
            "department": DEPTO, "section": "Oposiciones y concursos", "mainEntityOfPage": f"https://www.legegunea.euskadi.eus/x/{numero}",
            "text": {"content": "".join(f"<p>{p}</p>" for p in parrafos)}} | cambios


def pagina(*items, paginas=1) -> bytes:
    return json.dumps({"totalPages": paginas, "items": items}).encode()


def test_la_fecha_de_la_api_es_de_madrid():
    leido = bopv.parse_pagina(pagina(item(), item(1, section="Otras disposiciones")))["actos"]
    assert [(a["referencia"], a["publicado"]) for a in leido] == [("BOPV-202605421", date(2026, 12, 22))]


@pytest.mark.parametrize("cuerpo", [
    b"<html>Mantenimiento</html>", b"{}", pagina(item(publishDate="")), pagina(item(mainEntityOfPage="javascript:alert(1)")),
])
def test_si_cambia_el_formato_se_dice(cuerpo):
    with pytest.raises(ApiChangedError):
        bopv.parse_pagina(cuerpo)


@pytest.mark.parametrize(("titulo", "vale"), [
    (ORDEN, True), (FUNCIONAL, True),
    ("ORDEN por la que se convoca el proceso selectivo para ingreso en los cuerpos de maestros", False),  # sale en el BOE
    ("RESOLUCIÓN por la que se nombra el tribunal del proceso selectivo que se convoca por la Orden", False),
    ("RESOLUCIÓN por la que se convoca proceso selectivo para una bolsa de trabajo temporal", False),
    ("RESOLUCIÓN por la que se convoca proceso selectivo de personal laboral indefinido y la creación de la bolsa", True),
    ("RESOLUCIÓN por la que se convoca la provisión del puesto de responsable por libre designación", False),
])
def test_que_entra(titulo, vale):
    assert bopv.es_convocatoria(titulo) is vale


def test_una_ficha_por_escala():
    fichas, analisis, avisos = bopv.construir([acto(parrafos=[PLAZO, *MEDIO, *VETERINARIA])])
    assert not avisos and [f["referencia"] for f in fichas] == ["BOPV-202605421-1", "BOPV-202605421-2"]
    medio, veterinaria = fichas
    assert fuente_de(medio["referencia"]) == "BOPV"
    assert medio["titulo"] == "Escala de Medio Ambiente del Cuerpo Superior Facultativo"
    assert medio["plazas"] == {"convocadas": 32, "libres": 31, "internas": 0, "discapacidad_general": 1, "discapacidad_intelectual": 0}
    assert veterinaria["plazas"]["libres"] == veterinaria["plazas"]["convocadas"] == 10
    assert (medio["grupo_codigo"], medio["raw"]["grupo_origen"]) == ("A1", "ley")
    assert medio["requisitos"] == "Euskera: unas plazas exigen perfil lingüístico 3 y otras no."
    assert veterinaria["requisitos"] == "Euskera: se exige perfil lingüístico 3."
    assert (medio["plazos"][0]["inicio"], medio["plazos"][0]["fin"]) == ("2027-01-07", "2027-02-03")
    assert analisis[medio["referencia"]]["extraido"]["tasa"]["valor"] == 20.68
    assert web.ficha(medio)["requisitos"] == medio["requisitos"]


@pytest.mark.parametrize("hasta", ["las 14:00 horas del día", "las 14:00 del día", "el"])
def test_plazo_con_fechas(hasta):
    frase = f"Presentar las solicitudes desde el día 23 de marzo hasta {hasta} 22 de abril de 2026, según las bases."
    assert [(p["inicio"], p["fin"]) for p in bopv.plazo([frase], date(2026, 3, 20))[0]] == [("2026-03-23", "2026-04-22")]


def test_plazo_en_dias_es_estimado():
    frase = "El plazo de presentación de solicitudes será de {} contados a partir del siguiente al de la publicación en el {}."
    leido, _ = bopv.plazo([frase.format("quince días naturales", "Boletín Oficial del País Vasco")], date(2026, 10, 14))
    assert (leido[0]["plazo_id"], leido[0]["fin"]) == (PLAZO_ESTIMADO, "2026-10-29")
    sin, texto = bopv.plazo([frase.format("quince días naturales", "Boletín Oficial del Estado")], date(2026, 10, 14))
    assert sin == [] and "quince días" in texto


def test_osakidetza():
    parrafos = [
        "a) Convocatoria de turno libre: 100 destinos.", "b) Convocatoria de promoción interna: 30 destinos.", "Grupo A1: 25 euros.",
        "La titulación exigida para el acceso a la categoría de médico/a es la titulación de licenciado/a en medicina, "
        "de conformidad con el Anexo I del Decreto.",
    ]
    [f], analisis, _ = bopv.construir([acto(titulo=FUNCIONAL, parrafos=parrafos, departamento="Osakidetza-Servicio vasco de salud")])
    assert (f["titulo"], f["organismo"]) == ("Médico/a de familia", "Osakidetza-Servicio Vasco de Salud")
    assert f["plazas"]["convocadas"] == 130 and f["plazas"]["libres"] is None
    assert (f["grupo_codigo"], f["raw"]["grupo_origen"], f["titulacion"]) == ("A1", "anuncio", "Licenciado/a en medicina.")
    assert f["via"] == "Acceso libre y promoción interna" and analisis[f["referencia"]]["extraido"]["tasa"]["valor"] == 25


def test_si_la_tasa_y_el_titulo_no_cuadran_no_hay_grupo():
    parrafos = ["Grupo A2: 25 euros.", "La titulación exigida para el acceso a la categoría es la titulación de licenciado/a en derecho."]
    assert bopv.fichas_de(acto(titulo=FUNCIONAL, parrafos=parrafos))[0][0]["grupo_codigo"] is None


def test_nombres():
    varios = OSAKI.format("categorías (varios puestos funcionales) del grupo profesional de técnicos/as medios/as")
    assert bopv.nombre(varios, []) == "Técnicos/as medios/as (varios puestos)"
    prisiones = ("Se convocan 15 plazas de la Escala Jurídica de la Administración Penitenciaria del Cuerpo Superior Facultativo de la "
                 "Administración Penitenciaria de la Comunidad Autónoma de Euskadi, todas ellas por el turno libre")
    assert bopv.nombre("", [prisiones]) == "Escala Jurídica de la Administración Penitenciaria"


def test_titulacion_en_una_tabla_queda_vacia():
    frase = "Las titulaciones requeridas para el acceso a la escala son las titulaciones de grado"
    assert bopv.titulacion([frase + "."]) == "Grado."
    assert bopv.titulacion([frase + ":", "(Véase el .PDF)"]) == "" == bopv.titulacion([frase + ".", "(Véase el .PDF)"])


CAMBIO = "ORDEN de 20 de diciembre de 2026, de la Consejera, por la que se modifica la Orden de 16 de diciembre de 2026, " + ORDEN[53:]


def _con_cambio(titulo, *parrafos):
    return bopv.construir([
        acto(parrafos=[PLAZO, *MEDIO, *VETERINARIA]),
        acto(5500, titulo, parrafos, date(2026, 12, 30), date(2026, 12, 20)),
    ])[0]


def test_un_cambio_se_avisa_solo_en_su_escala():
    medio, veterinaria = _con_cambio(CAMBIO, "En la Escala de Medio Ambiente del Cuerpo Superior Facultativo, donde dice 32 plazas…")
    assert "BOPV-202605500" in medio["observaciones"] and medio["plazas"]["convocadas"] is None
    assert medio["disposiciones"][0]["mas_informacion"].endswith("/5500")
    assert veterinaria["observaciones"] == "" and veterinaria["plazas"]["convocadas"] == 10


def test_un_cambio_de_otra_orden_no_se_aplica():
    otra = CAMBIO.replace("Orden de 16 de diciembre", "Orden de 3 de marzo")
    assert all(f["observaciones"] == "" for f in _con_cambio(otra, "Donde dice 32 plazas…"))


NUEVO = "Se abre un nuevo plazo de presentación de solicitudes, que se iniciará el 7 de enero de 2027 y finalizará el {} de febrero de 2027."


def test_un_plazo_nuevo_sustituye_al_anterior():
    assert {f["plazos"][0]["fin"] for f in _con_cambio(CAMBIO, NUEVO.format(20))} == {"2027-02-20"}


def test_plazo_reabierto_de_una_convocatoria_antigua():
    [f], _, _ = bopv.construir([acto(titulo=CAMBIO, parrafos=["Se propuso abrir un nuevo plazo de presentación.", NUEVO.format(3)])])
    assert f["plazos"][0]["fin"] == "2027-02-03" and f["raw"]["plazo_reabierto"]
    assert f["plazas"]["convocadas"] is None and "convocatoria original" in f["observaciones"]
    assert bopv.construir([acto(titulo=CAMBIO, parrafos=["Donde dice 3, debe decir 4."])])[0] == []


def _fetcher(tmp_path, responder) -> Fetcher:
    return Fetcher(Cache(tmp_path), pacing=0, transport=httpx.MockTransport(responder))


def test_sincronizar_lee_todas_las_paginas_y_solo_las_fechas_pedidas(tmp_path):
    def responder(peticion):
        if "/2026/11" in peticion.url.path:
            return httpx.Response(200, content=pagina(item(9, publishDate="2026-11-02T23:00:00Z")))
        n = int(peticion.url.params["currentPage"])
        return httpx.Response(200, content=pagina(item(5420 + n), paginas=2))

    fichas, _, avisos = bopv.sincronizar(_fetcher(tmp_path, responder), date(2026, 11, 9), date(2026, 12, 24))
    assert [f["referencia"] for f in fichas] == ["BOPV-202605421-1", "BOPV-202605422-1"] and avisos == []


def test_si_no_responde_se_avisa_y_se_sigue(tmp_path):
    fichas, _, avisos = bopv.sincronizar(_fetcher(tmp_path, lambda _: httpx.Response(404)), date(2026, 12, 1), date(2026, 12, 24))
    assert fichas == [] and "BOPV: no se pudo leer 12/2026" in avisos[0]
