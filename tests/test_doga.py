"""Diario Oficial de Galicia: textos inventados con la estructura de los reales, sin red."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from oposiciones.cache import Cache
from oposiciones.errors import ApiChangedError
from oposiciones.http import Fetcher
from oposiciones.normalize import fuente_de
from oposiciones.providers import doga

DIA = date(2026, 12, 11)
AUXILIAR = (
    "RESOLUCIÓN de 4 de diciembre de 2026 por la que se convoca el proceso selectivo, mediante el "
    "sistema de oposición, para el ingreso por el turno de acceso libre en el cuerpo auxiliar de la "
    "Administración general de la Comunidad Autónoma de Galicia, subgrupo C2."
)
SERGAS = (
    "RESOLUCIÓN de 19 de noviembre de 2026, de la Dirección General de Recursos Humanos, por la que "
    "se convoca concurso-oposición para el ingreso en la categoría de médico/a de familia."
)
TEXTO = [
    "El objeto del proceso selectivo es la cobertura de ciento diez (110) plazas del cuerpo auxiliar.",
    "Del total de plazas convocadas se reservarán catorce (14) plazas para ser cubiertas por personas "
    "con discapacidad con un grado igual o superior al 33 %.",
    "I.2.3. Titulación académica: estar en posesión del título de graduado en educación secundaria "
    "obligatoria. Asimismo, se observará lo establecido en la Orden EDU/1603/2009.",
    "El plazo para presentar las solicitudes será de veinte (20) días hábiles, que se contarán a "
    "partir del día siguiente al de la publicación de esta convocatoria en el Diario Oficial de "
    "Galicia (DOG).",
]
TEXTO_SERGAS = [
    "Las solicitudes de participación se podrán presentar desde el día siguiente al de la publicación "
    "de esta resolución en el Diario Oficial de Galicia hasta el 15 de enero de 2027, ambos incluidos.",
    "Titulación: estar en posesión de la titulación que se especifica en el anexo I.",
    "ANEXO I", "Plazas y titulación", "Categoría", "Subgrupo", "Acceso libre", "Promoción interna",
    "Discapacidad", "Total", "Titulación", "Médico/a de familia", "A1", "13", "5", "2", "20",
    "– Título de médico especialista.", "– Permiso de conducir de la clase B.", "ANEXO II",
]


def item(titulo: str, organismo: str = "Consellería de Hacienda") -> dict[str, str]:
    return {"referencia": "DOG-G0597-041226-0001", "titulo": titulo, "organismo": organismo,
            "url": "https://www.xunta.gal/dog/Publicados/2026/20261211/AnuncioG0597-041226-0001_es.html"}


def seccion(nombre: str, *titulos: str, organismo: str = "Consellería de Hacienda") -> str:
    return f'<p class="dog-toc-nivel-1">{nombre}</p><p class="dog-toc-organismo">{organismo}</p>' + "".join(
        f'<li><a href="/dog/Publicados/2026/20261211/AnuncioG0597-041226-{n:04}_es.html" target="_self">{t}</a></li>'
        for n, t in enumerate(titulos, 1)
    )


def pagina(titulo: str, parrafos: list[str]) -> str:
    cuerpo = "".join(f'<p class="dog-base-sangria">{p}</p>' for p in parrafos)
    return (f'<p>menú</p><p class="dog-texto-sumario">{titulo}</p>{cuerpo}'
            '<div class="navegacionAnuncio"><a>Ir al anterior</a></div>')


@pytest.mark.parametrize(("titulo", "organismo", "vale"), [
    (AUXILIAR, "Consellería de Hacienda", True),
    (SERGAS, "Servicio Gallego de Salud", True),
    (AUXILIAR.replace("se convoca el", "se nombra el tribunal del"), "Consellería de Hacienda", False),
    ("ORDEN por la que se convoca para la elección de destino a las personas aspirantes del proceso "
     "selectivo.", "Consellería de Hacienda", False),
    ("ORDEN por la que se convoca la provisión, por el sistema de libre designación, de un puesto.",
     "Consellería do Mar", False),
    (AUXILIAR, "Universidad de Vigo", False),
])
def test_que_es_una_convocatoria(titulo, organismo, vale):
    assert doga.es_convocatoria(titulo, organismo) is vale


def test_ficha_de_la_xunta():
    ficha = doga.registro(item(AUXILIAR), "\n".join(TEXTO), DIA)
    assert ficha["titulo"] == "Cuerpo auxiliar de la Xunta de Galicia"
    assert (ficha["grupo_codigo"], ficha["via"], ficha["comunidad"]) == ("C2", "Acceso libre", "GALICIA")
    assert ficha["plazas"] == {"convocadas": 110, "libres": 96, "internas": 0,
                               "discapacidad_general": 14, "discapacidad_intelectual": 0}
    assert (ficha["plazos"][0]["inicio"], ficha["plazos"][0]["fin"]) == ("2026-12-12", "2027-01-13")
    assert ficha["plazos"][0]["plazo_id"] == doga.PLAZO_ESTIMADO
    assert ficha["titulacion"].endswith("educación secundaria obligatoria.")
    assert ficha["raw"]["servicios"] == ["Auxiliar administrativo"]


def test_ficha_del_sergas_con_fecha_exacta_y_tabla():
    ficha = doga.registro(item(SERGAS), "\n".join(TEXTO_SERGAS), DIA)
    assert ficha["titulo"] == "Médico/a de familia"
    assert ficha["grupo_codigo"] == "A1"
    assert ficha["plazas"]["convocadas"] == 20 and ficha["plazas"]["libres"] == 13
    assert ficha["plazos"][0]["fin"] == "2027-01-15"
    assert ficha["plazos"][0]["plazo_id"] != doga.PLAZO_ESTIMADO
    assert "Permiso de conducir" in ficha["titulacion"]


def test_titulo_y_plazas_de_una_escala():
    titulo = AUXILIAR.replace("subgrupo C2.", "subgrupo C2, escala auxiliar de clínica.")
    texto = "El objeto es la cobertura de plazas del cuerpo.\nEl número de plazas convocadas en la escala auxiliar de clínica, será de tres (3), de las que una (1) está reservada.\nNo se aprobará a más personas que el número de plazas convocadas."
    ficha = doga.registro(item(titulo), texto, DIA)
    assert ficha["titulo"] == "Cuerpo auxiliar de la Xunta de Galicia, escala auxiliar de clínica"
    assert ficha["plazas"]["convocadas"] == 3 and ficha["plazas"]["libres"] is None
    dos = doga.registro(item(titulo), f"{texto}\n{texto}", DIA)
    assert dos["plazas"]["convocadas"] is None


def test_plazas_reservadas_a_discapacidad_intelectual():
    titulo = AUXILIAR.replace("subgrupo C2.", "en plazas reservadas para ser cubiertas por personas que acrediten discapacidad intelectual.")
    ficha = doga.registro(item(titulo), TEXTO[0], DIA)
    assert ficha["titulo"].endswith("(plazas reservadas a discapacidad intelectual)")
    assert ficha["plazas"]["libres"] == 0 and ficha["plazas"]["discapacidad_intelectual"] == 110


def test_una_tabla_que_no_cuadra_no_da_plazas():
    ficha = doga.registro(item(SERGAS), "\n".join(TEXTO_SERGAS).replace("\n20\n", "\n21\n"), DIA)
    assert ficha["plazas"]["convocadas"] is None
    assert ficha["titulacion"] == ""


def test_el_plazo_que_cuenta_desde_otro_boletin_no_se_calcula():
    texto = "\n".join(TEXTO).replace("Diario Oficial de Galicia (DOG)", "Boletín Oficial del Estado")
    ficha = doga.registro(item(AUXILIAR), texto, DIA)
    assert ficha["plazos"] == []
    assert "Boletín Oficial del Estado" in ficha["raw"]["plazo_texto"]


def test_el_analisis_no_copia_firmas_ni_temarios_dudosos():
    texto = "\n".join([*TEXTO, "Tema 1. Uno.", "Tema 2. Dos.", "Tema extra. Tres."])
    analisis = doga.analizar(texto, doga.registro(item(AUXILIAR), texto, DIA))["extraido"]
    assert analisis["titulacion"] is None and analisis["temario"] is None


def test_formato_desconocido():
    with pytest.raises(ApiChangedError):
        doga.parse_seccion(b"<html></html>")
    with pytest.raises(ApiChangedError):
        doga.parse_anuncio(b"<html></html>")


def _fetcher(tmp_path, responder) -> Fetcher:
    return Fetcher(Cache(tmp_path), pacing=0, transport=httpx.MockTransport(responder))


def test_sincronizar(tmp_path):
    def responder(peticion: httpx.Request) -> httpx.Response:
        ruta = peticion.url.path
        if ruta.endswith("20261211/Secciones3_es.html"):  # ese día falta una sección anterior
            return httpx.Response(200, text=seccion("IV. Oposiciones y concursos", AUXILIAR, SERGAS, "ORDEN de cese."))
        if ruta.endswith("20261211/Secciones2_es.html"):
            return httpx.Response(200, text=seccion("III. Otras disposiciones", AUXILIAR))
        if ruta.endswith("-0001_es.html"):
            return httpx.Response(200, text=pagina(AUXILIAR, TEXTO))
        if ruta.endswith("-0002_es.html"):
            return httpx.Response(200, text="<html>otro diseño</html>")
        return httpx.Response(404)

    with _fetcher(tmp_path, responder) as fetcher:
        fichas, analisis, avisos = doga.sincronizar(fetcher, date(2026, 12, 9), DIA)
    assert [f["referencia"] for f in fichas] == ["DOG-G0597-041226-0001"]
    assert set(analisis) == {"DOG-G0597-041226-0001"}
    assert avisos == ["DOG: no se pudo leer DOG-G0597-041226-0002 (ApiChangedError)"]


def test_si_el_dog_falla_no_se_insiste(tmp_path):
    with _fetcher(tmp_path, lambda _: httpx.Response(200, text="<html>mantenimiento</html>")) as fetcher:
        fichas, _, avisos = doga.sincronizar(fetcher, date(2026, 11, 1), DIA)
    assert fichas == []
    assert "tres días seguidos" in avisos[0]


def test_fuente_de():
    assert [fuente_de(r) for r in ("BOE-A-2026-1", "DOG-G0597-041226-0001", "223601", None)] == ["BOE", "DOG", "PAG", "PAG"]


# --- Correcciones ---------------------------------------------------------------------------------

CITA = "Advertido un error en la citada resolución, publicada en el Diario Oficial de Galicia número 236, de 11 de diciembre de 2026, es necesario corregirlo:"
CORRECCION = "CORRECCIÓN DE ERRORES. R" + AUXILIAR[1:].replace("RESOLUCIÓN", "Resolución").replace("ESOLUCIÓN", "esolución")
DIA_CORRECCION = date(2026, 12, 18)


def corregida(*parrafos: str, titulo: str = CORRECCION, originales=(AUXILIAR,), texto=TEXTO):
    """Las fichas de ``originales`` tras una corrección publicada una semana después."""
    leidos = [{"item": {**item(t), "referencia": f"DOG-{n}"}, "dia": DIA} for n, t in enumerate(originales)]
    c = doga.interpretar({**item(titulo), "referencia": "DOG-C"}, "\n".join([titulo, CITA, *parrafos]), DIA_CORRECCION)
    referencias, dudosa = doga._corregidas(c, leidos)
    return {
        x["item"]["referencia"]: doga.ficha_corregida(
            x["item"], "\n".join([x["item"]["titulo"], *texto]), DIA,
            [{**c, "dudosa": dudosa}] if x["item"]["referencia"] in referencias else [],
        )
        for x in leidos
    }


def test_que_es_una_correccion():
    assert doga.es_correccion(CORRECCION)
    assert not doga.es_convocatoria(CORRECCION)
    assert not doga.es_correccion(AUXILIAR)
    assert not doga.es_correccion(CORRECCION.replace("se convoca el", "se nombra el tribunal del"))
    assert not doga.es_correccion(CORRECCION, "Universidad de Vigo")


def test_la_correccion_cambia_la_titulacion_y_se_explica():
    ficha = corregida("En la base I.2.3, donde dice:", "«estar en posesión del título de graduado en educación secundaria obligatoria».",
                      "Debe decir:", "«estar en posesión del título de bachillerato».")["DOG-0"][0]
    assert ficha["titulacion"] == "estar en posesión del título de bachillerato."
    assert ficha["observaciones"].startswith("El DOG publicó una corrección el 18/12/2026 (DOG-C) que cambia «")
    assert ficha["disposiciones"][0]["id"] == "DOG-C"
    assert ficha["plazos"][0]["fin"] == "2027-01-13"


def test_solo_se_cambia_si_aparece_las_veces_que_dice_el_dog():
    texto = [*TEXTO, TEXTO[2]]  # la misma frase en dos bases y solo se corrige una
    par = ["donde dice:", "«título de graduado en educación secundaria obligatoria».", "Debe decir:", "«título de bachillerato»."]
    una = corregida(*par, texto=texto)["DOG-0"][0]
    assert "secundaria" in una["titulacion"] and "corrección" in una["observaciones"]
    assert "bachillerato" in corregida(*par, *par, texto=texto)["DOG-0"][0]["titulacion"]


def test_entre_varias_del_mismo_dia_manda_el_cuerpo():
    otra = AUXILIAR.replace("cuerpo auxiliar", "cuerpo administrativo").replace("C2", "C1")
    fichas = corregida("Cambia una página.", originales=(otra, AUXILIAR), titulo=CORRECCION.replace("en el cuerpo", "el cuerpo"))
    assert fichas["DOG-0"][0]["observaciones"] == ""
    assert "corrección" in fichas["DOG-1"][0]["observaciones"]
    assert "no está claro" not in fichas["DOG-1"][0]["observaciones"]


def test_si_no_se_sabe_cual_es_solo_se_avisa():
    fichas = corregida("donde dice:", "«ciento diez (110) plazas».", "Debe decir:", "«doce (12) plazas».", originales=(AUXILIAR, AUXILIAR))
    for ficha, _ in fichas.values():
        assert ficha["plazas"]["convocadas"] == 110
        assert "no está claro" in ficha["observaciones"]


def test_no_se_mezcla_con_la_de_otro_dia():
    ficha = corregida("x", titulo=CORRECCION.replace("4 de diciembre", "3 de diciembre"))["DOG-0"][0]
    assert ficha["observaciones"] == "" and ficha["disposiciones"] == []


def test_nuevo_plazo_y_sin_efecto():
    abre = "Se abre un nuevo plazo de presentación de solicitudes, que será de veinte (20) días hábiles contados a partir del día siguiente al de la publicación en el Diario Oficial de Galicia."
    ficha = corregida(abre)["DOG-0"][0]
    assert ficha["raw"]["plazo_reabierto"] is True
    assert ficha["plazos"][0]["inicio"] == "2026-12-19" and ficha["plazos"][0]["fin"] > "2027-01-13"
    sin_fecha = corregida("Se amplía el plazo de presentación de solicitudes hasta nuevo aviso.")["DOG-0"][0]
    assert sin_fecha["plazos"][0]["fin"] == "2027-01-13" and "hay que mirarla" in sin_fecha["observaciones"]
    anula = "RESOLUCIÓN de 17 de diciembre de 2026 por la que se deja sin efecto la R" + CORRECCION.split(". R", 1)[1]
    assert corregida("Queda sin efecto.", titulo=anula)["DOG-0"] is None


def test_sincronizar_junta_la_correccion_con_su_original(tmp_path):
    def responder(peticion: httpx.Request) -> httpx.Response:
        ruta = peticion.url.path
        if ruta.endswith("20261211/Secciones4_es.html"):
            return httpx.Response(200, text=seccion("IV. Oposiciones y concursos", AUXILIAR))
        if ruta.endswith("20261218/Secciones4_es.html"):
            return httpx.Response(200, text=seccion("IV. Oposiciones y concursos", CORRECCION).replace("20261211", "20261218").replace("041226-0001", "171226-0009"))
        if ruta.endswith("041226-0001_es.html"):
            return httpx.Response(200, text=pagina(AUXILIAR, TEXTO))
        if ruta.endswith("171226-0009_es.html"):
            return httpx.Response(200, text=pagina(CORRECCION, [CITA, "donde dice:", "«catorce (14) plazas».", "Debe decir:", "«quince (15) plazas»."]))
        return httpx.Response(404)

    with _fetcher(tmp_path, responder) as fetcher:
        fichas, analisis, avisos = doga.sincronizar(fetcher, DIA, DIA_CORRECCION)
    assert avisos == []
    assert [f["referencia"] for f in fichas] == ["DOG-G0597-041226-0001"] == list(analisis)
    assert fichas[0]["plazas"]["libres"] == 95
    assert "«catorce (14)» por «quince (15)»" in fichas[0]["observaciones"]


def test_un_dia_sin_seccion_no_se_vuelve_a_pedir(tmp_path, monkeypatch):
    pedidas = []
    monkeypatch.setattr(doga, "today", lambda: date(2026, 12, 24))
    with _fetcher(tmp_path, lambda p: pedidas.append(p) or httpx.Response(404)) as fetcher:
        for _ in range(2):
            assert doga.anuncios_del_dia(fetcher, date(2026, 12, 8)) == []
        assert len(pedidas) == 4
        for _ in range(2):  # reciente: puede publicarse aún
            assert doga.anuncios_del_dia(fetcher, date(2026, 12, 24)) == []
        assert len(pedidas) == 12
