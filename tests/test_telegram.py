"""Mensaje diario de Telegram: fichas inventadas y sin red."""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest

from oposiciones import telegram

TOKEN = "123456:CLAVE-secreta"
CANAL = "-100999"
CANAL_PRUEBA = "@canal_de_prueba"
SITIO = "https://ejemplo.es"
DIA = date(2026, 12, 24)


@pytest.fixture(autouse=True)
def por_la_manana(monkeypatch):
    """Los textos no dependen de la hora a la que se pasan los tests."""
    monkeypatch.setattr(telegram, "_ahora", lambda: datetime(2026, 12, 24, 8, tzinfo=timezone.utc))


def ficha(ref: str = "BOE-A-2026-1", **cambios) -> dict:
    return {
        "referencia": ref, "titulo": "Administrativo", "organismo": "Ayuntamiento de Lugo",
        "ambito": "LOCAL", "comunidad": "GALICIA", "grupo_codigo": "C1", "plazas": 2,
        "cierre": "2027-01-23", "cierre_estimado": False, "estado": "abierto", "fuente": "BOE",
        "fecha_publicacion": "2026-12-24",
    } | cambios


def componer(*fichas: dict, **opciones) -> str:
    return telegram.componer(fichas, dia=DIA, sitio=SITIO, **opciones)


class Bot:
    """Telegram de mentira: guarda lo que le llega y contesta lo que se le diga."""

    def __init__(self) -> None:
        self.mensajes: list[dict] = []
        self.respuesta: httpx.Response | Exception = httpx.Response(200, json={"ok": True})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/bot{TOKEN}/sendMessage"
        self.mensajes.append(json.loads(request.content))
        if isinstance(self.respuesta, Exception):
            raise self.respuesta
        return self.respuesta


class Entorno:
    def __init__(self, carpeta: Path) -> None:
        self.bot = Bot()
        self.datos = carpeta / "convocatorias.json"
        self.lista = carpeta / "cache" / "enviadas.json"
        self.salida = carpeta / "output"

    def ejecutar(self, *fichas: dict, args: tuple[str, ...] | None = None) -> int:
        self.datos.write_text(json.dumps({"convocatorias": fichas}), encoding="utf-8")
        self.salida.write_text("")
        if args is None:
            args = ("--enviar", "--lista", str(self.lista))
        return telegram.main(
            ["--datos", str(self.datos), *args], transport=httpx.MockTransport(self.bot)
        )

    @property
    def guardar(self) -> bool:
        return "guardar=true" in self.salida.read_text()

    def leida(self) -> dict:
        return json.loads(self.lista.read_text())


@pytest.fixture
def entorno(tmp_path, monkeypatch) -> Entorno:
    e = Entorno(tmp_path)
    monkeypatch.setenv("TELEGRAM_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CANAL", CANAL)
    monkeypatch.setenv("TELEGRAM_CANAL_PRUEBA", CANAL_PRUEBA)
    monkeypatch.setenv("SITE_URL", SITIO + "/")
    monkeypatch.setenv("GITHUB_OUTPUT", str(e.salida))
    return e


# -------------------------------------------------------------------------------- qué es nuevo


def test_primer_dia_marca_todo_y_no_envia(entorno, capsys):
    assert entorno.ejecutar(ficha("A"), ficha("B", estado="desconocido")) == 0
    assert entorno.bot.mensajes == []
    assert entorno.leida() == {"enviadas": ["A", "B"], "en_duda": [], "fuentes": ["BOE"]}
    assert entorno.guardar
    assert "::warning::" in capsys.readouterr().out


@pytest.mark.parametrize("contenido", ["{", "[]", '{"enviadas": []}'])
def test_lista_ilegible_como_el_primer_dia(entorno, contenido):
    entorno.lista.parent.mkdir()
    entorno.lista.write_text(contenido)
    entorno.ejecutar(ficha("A"))
    assert entorno.bot.mensajes == []
    assert entorno.leida()["enviadas"] == ["A"]


def test_novedades_y_repeticion(entorno):
    entorno.ejecutar(ficha("A"))
    # La fecha de publicación es antigua: cuenta la lista.
    hoy = [ficha("A"), ficha("B", titulo="Conserje", fecha_publicacion="2026-11-01"),
           ficha("C", titulo="Cerrada", estado="cerrado"),
           ficha("D", titulo="Sin plazo", estado="desconocido"),
           ficha("E", titulo="Por abrir", estado="proximo")]
    assert entorno.ejecutar(*hoy) == 0
    (mensaje,) = entorno.bot.mensajes
    assert mensaje["chat_id"] == CANAL
    assert mensaje["parse_mode"] == "HTML"
    assert mensaje["link_preview_options"] == {"is_disabled": True}
    botones = [b for fila in mensaje["reply_markup"]["inline_keyboard"] for b in fila]
    assert [(b["text"], b["url"]) for b in botones] == [
        ("Ver todas", f"{SITIO}/buscar/"),
        ("🤖 Pregúntaselo a tu IA", f"{SITIO}/#conectar"),
    ]
    assert "Conserje" in mensaje["text"] and "Por abrir" in mensaje["text"]
    assert not re.search("Administrativo|Cerrada|Sin plazo", mensaje["text"])
    assert entorno.leida()["enviadas"] == ["A", "B", "E"]
    assert entorno.guardar

    # Repetir no duplica; la que no tenía plazo sale el día que lo tiene.
    entorno.ejecutar(*hoy)
    assert len(entorno.bot.mensajes) == 1
    assert not entorno.guardar
    entorno.ejecutar(*hoy, ficha("D", titulo="Sin plazo"))
    assert "Sin plazo" in entorno.bot.mensajes[1]["text"]


def test_una_que_desaparece_y_vuelve_no_se_repite(entorno):
    entorno.ejecutar(ficha("A"), ficha("G", fuente="DOG"))
    entorno.ejecutar(ficha("A"))
    entorno.ejecutar(ficha("A"), ficha("G", fuente="DOG"))
    assert entorno.bot.mensajes == []


def test_fuente_nueva_se_da_por_vista_y_las_demas_siguen(entorno, capsys):
    entorno.ejecutar(ficha("A"))
    capsys.readouterr()
    con_dog = [ficha("A"), ficha("B", titulo="Conserje"), ficha("G1", titulo="Gallega", fuente="DOG"),
               ficha("G2", titulo="Gallega", fuente="DOG", estado="desconocido")]
    entorno.ejecutar(*con_dog)
    (mensaje,) = entorno.bot.mensajes
    assert "Conserje" in mensaje["text"] and "Gallega" not in mensaje["text"]
    assert "::warning::Telegram: fuente nueva DOG: 2 " in capsys.readouterr().out
    assert entorno.leida() == {
        "enviadas": ["A", "B", "G1", "G2"], "en_duda": [], "fuentes": ["BOE", "DOG"]}
    # Al día siguiente ya es una fuente más.
    entorno.ejecutar(*con_dog, ficha("G3", titulo="Gallega", fuente="DOG"))
    assert "Gallega" in entorno.bot.mensajes[1]["text"]


def test_fuente_nueva_sin_mas_novedades_guarda_la_lista(entorno):
    entorno.ejecutar(ficha("A"))
    entorno.ejecutar(ficha("A"), ficha("J", fuente="BOJA"))
    assert entorno.bot.mensajes == []
    assert entorno.guardar


def test_fuente_nueva_se_guarda_aunque_falle_el_envio(entorno):
    entorno.ejecutar(ficha("A"))
    entorno.bot.respuesta = httpx.Response(400, json={"ok": False})
    entorno.ejecutar(ficha("A"), ficha("B"), ficha("J", fuente="BOJA"))
    assert entorno.guardar
    assert entorno.leida() == {"enviadas": ["A", "J"], "en_duda": [], "fuentes": ["BOE", "BOJA"]}


# ------------------------------------------------------------------------------------- mensaje


def test_mensaje_completo():
    texto = componer(
        ficha("BOE-A-2026-1"),
        ficha("DOG-1", titulo="Médico", organismo="Sergas", grupo_codigo=None, grupos=["A1", "A2"],
              plazas=1200, cierre_estimado=True, fuente="DOG"),
        ficha("BOE-A-2026-2", titulo="Ordenanza", organismo="Ministerio", ambito="NACIONAL",
              comunidad=None, grupo_codigo="SIN", plazas=1),
    )
    assert texto == (
        "👋 <b>¡Buenos días, opositores!</b>\n"
        "Hoy traemos <b>3 convocatorias nuevas</b> con <b>1.203 plazas</b>. Toca la que te interese "
        "para ver los requisitos y el plazo.\n\n"
        "📅 24 de diciembre\n\n"
        "<b>Estatales</b>\n"
        f'• <a href="{SITIO}/convocatoria/BOE-A-2026-2/">Ordenanza</a> · Ministerio · AP · 1 plaza'
        " · cierra el 23 ene\n\n"
        "<b>Galicia</b>\n"
        f'• <a href="{SITIO}/convocatoria/DOG-1/">Médico</a> · Sergas · A1/A2 · 1.200 plazas'
        " · ≈ 23 ene\n"
        f'• <a href="{SITIO}/convocatoria/BOE-A-2026-1/">Administrativo</a> · Ayto. de Lugo · C1'
        " · 2 plazas · cierra el 23 ene\n\n"
        "¡Mucho ánimo con el estudio! 💪\n\n"
        '<a href="https://www.boe.es">Basado en datos de la Agencia Estatal Boletín Oficial del '
        "Estado</a>\n"
        '<a href="https://www.xunta.gal/diario-oficial-galicia">Basado en datos del Diario Oficial '
        "de Galicia (Xunta de Galicia)</a>\n"
        "≈ cierre estimado: confírmalo en el boletín\n"
        "Canal no oficial"
    )


def test_cita_de_castilla_y_leon():
    assert "Junta de Castilla y León (CC BY 4.0)" in componer(ficha(fuente="CYL"))


def test_datos_que_faltan_se_omiten():
    texto = componer(ficha(organismo=None, grupo_codigo=None, grupos=["A2"], grupo_incompleto=True,
                           plazas=None, cierre=None))
    assert "\n• <a href=\"https://ejemplo.es/convocatoria/BOE-A-2026-1/\">Administrativo</a>\n" in texto
    assert "None" not in texto


@pytest.mark.parametrize(("plazas", "frase"), [
    ([1], "Hoy traemos <b>1 convocatoria nueva</b> con <b>1 plaza</b>. Tócala para ver"),
    ([2, 3], "<b>2 convocatorias nuevas</b> con <b>5 plazas</b>. Toca la que te interese para ver"),
    # Con alguna sin plazas, el total es un mínimo; sin ninguna, no se dice.
    ([2, None], "<b>2 convocatorias nuevas</b> con al menos <b>2 plazas</b>. Toca"),
    ([None, None], "Hoy traemos <b>2 convocatorias nuevas</b>. Toca"),
    ([None], "Hoy traemos <b>1 convocatoria nueva</b>. Tócala"),
])
def test_introduccion(plazas, frase):
    assert frase in componer(*(ficha(f"R{n}", plazas=p) for n, p in enumerate(plazas)))


INTERNA, MIXTA = "Promoción interna", "Acceso libre y promoción interna"


@pytest.mark.parametrize(("fichas", "frase"), [
    # Sin ninguna, como siempre.
    ([{"plazas": 5, "via": "Acceso libre"}, {"plazas": 1}], "con <b>6 plazas</b>. Toca"),
    ([{"plazas": 74, "via": INTERNA}, {"plazas": 77}],
     "con <b>151 plazas</b>, 74 de ellas solo de promoción interna. Toca"),
    # De las mixtas, solo las de ese turno.
    ([{"plazas": 10, "plazas_internas": 4, "via": MIXTA}, {"plazas": 3, "via": INTERNA}],
     "con <b>13 plazas</b>, 7 de ellas solo de promoción interna. Toca"),
    # Si de alguna no se sabe cuántas son, el número es un mínimo o no se dice.
    ([{"plazas": 10, "plazas_internas": None, "via": MIXTA}, {"plazas": 3, "via": INTERNA}],
     "con <b>13 plazas</b>, al menos 3 de ellas solo de promoción interna. Toca"),
    ([{"plazas": 10, "plazas_internas": None, "via": MIXTA}], "con <b>10 plazas</b>. Tócala"),
    ([{"plazas": None, "via": INTERNA}, {"plazas": 3}], "con al menos <b>3 plazas</b>. Toca"),
    # Todas.
    ([{"plazas": 60, "via": INTERNA}, {"plazas": 14, "via": INTERNA}],
     "con <b>74 plazas</b>, todas solo de promoción interna. Toca"),
    ([{"plazas": 1, "via": INTERNA}], "con <b>1 plaza</b>, solo de promoción interna. Tócala"),
    ([{"plazas": None, "via": INTERNA}],
     "<b>1 convocatoria nueva</b>, solo de promoción interna. Tócala"),
])
def test_introduccion_con_promocion_interna(fichas, frase):
    assert frase in componer(*(ficha(f"R{n}", **f) for n, f in enumerate(fichas)))


DIAS, TARDES, NOCHES = "¡Buenos días", "¡Buenas tardes", "¡Buenas noches"


@pytest.mark.parametrize(("utc", "saludo"), [
    # Invierno: España va una hora por delante de UTC.
    ("2026-12-24T23:00", DIAS),  # 00:00
    ("2026-12-24T12:59", DIAS),  # 13:59
    ("2026-12-24T13:00", TARDES),  # 14:00
    ("2026-12-24T19:59", TARDES),  # 20:59
    ("2026-12-24T20:00", NOCHES),  # 21:00
    ("2026-12-24T22:59", NOCHES),  # 23:59
    # Verano: dos horas.
    ("2027-07-01T11:59", DIAS),
    ("2027-07-01T12:00", TARDES),
    ("2027-07-01T18:59", TARDES),
    ("2027-07-01T19:00", NOCHES),
    # La misma hora UTC, la víspera y el día en que cambia la hora.
    ("2027-03-27T12:30", DIAS),
    ("2027-03-28T12:30", TARDES),
    ("2026-10-24T12:30", TARDES),
    ("2026-10-25T12:30", DIAS),
])
def test_saludo_segun_la_hora_espanola(monkeypatch, utc, saludo):
    momento = datetime.fromisoformat(utc).replace(tzinfo=timezone.utc)
    monkeypatch.setattr(telegram, "_ahora", lambda: momento)
    assert componer(ficha()).startswith(f"👋 <b>{saludo}, opositores!</b>\n")


def test_la_hora_es_la_de_ahora(monkeypatch):
    monkeypatch.undo()
    assert abs((datetime.now(timezone.utc) - telegram._ahora()).total_seconds()) < 60


def test_escapa_el_html():
    texto = componer(ficha('X"><b>', titulo="Técnico <b> & Cía", organismo="A&B <i>"))
    assert "Técnico &lt;b&gt; &amp; Cía</a> · A&amp;B &lt;i&gt;" in texto
    assert "/convocatoria/X%22%3E%3Cb%3E/" in texto


@pytest.mark.parametrize(("cambios", "grupo"), [
    ({"comunidad": "MADRID, COMUNIDAD DE"}, "Comunidad de Madrid"),
    ({"comunidad": "ARAGÓN"}, "Aragón"),
    ({"comunidad": None}, "Sin ubicación"),
    ({"comunidad": None, "ambito": "INTERNACIONAL"}, "Internacional"),
])
def test_nombre_del_grupo(cambios, grupo):
    assert f"<b>{grupo}</b>" in componer(ficha(**cambios))


def test_estatal_con_sitio_va_en_su_comunidad():
    texto = componer(ficha("A", ambito="NACIONAL"), ficha("B", ambito="NACIONAL", comunidad=None))
    assert _por_grupo(texto) == {"Estatales": ["B"], "Galicia": ["A"]}


def test_titulo_largo_o_reabierto():
    texto = componer(ficha(titulo="Reapertura para algunas de estas plazas: " + "Conserje; " * 40))
    assert ">Conserje; Conserje" in texto
    assert "Conserje…</a>" in texto


def _por_grupo(texto: str) -> dict[str, list[str]]:
    """Referencias que salen bajo cada título, en orden."""
    bloques = [b for b in texto.split("\n\n") if "\n• " in b]
    return {re.sub("<[^>]+>", "", b.split("\n")[0]): re.findall(r"convocatoria/([^/]+)/", b)
            for b in bloques}


def test_las_que_se_leen_igual_van_juntas():
    """Dos plazas distintas de la Universidad de Oviedo parecían una línea repetida."""
    texto = componer(ficha("A"), ficha("B"), ficha("C", plazas=1))
    assert (
        f'• <a href="{SITIO}/convocatoria/A/">Administrativo</a> ('
        f'<a href="{SITIO}/convocatoria/B/">2 convocatorias</a>) · Ayto. de Lugo · C1 · '
        "2 plazas cada una · cierra el 23 ene\n"
        f'• <a href="{SITIO}/convocatoria/C/">Administrativo</a> · Ayto. de Lugo · C1 · 1 plaza ·'
    ) in texto
    assert "<b>3 convocatorias nuevas</b> con <b>5 plazas</b>" in texto

    texto = componer(ficha("A"), ficha("B"), ficha("C"))
    assert "Administrativo (3 convocatorias: 2.ª, 3.ª) · Ayto. de Lugo" in re.sub("<[^>]+>", "", texto)
    assert re.findall(r"convocatoria/(.)/", texto) == ["A", "B", "C"]


def test_promocion_interna_se_dice():
    """Dos del mismo cuerpo parecían repetidas, y a una solo se presenta quien ya es funcionario."""
    texto = componer(ficha("A", via="Promoción interna", plazas=5), ficha("B", via="Acceso libre"),
                     ficha("C", via="Acceso libre y promoción interna", plazas=1))
    lineas = [linea for linea in texto.split("\n") if linea.startswith("•")]
    assert ["solo promoción interna" in linea for linea in lineas] == [True, False, False]
    assert "Ayto. de Lugo · solo promoción interna · C1 · 5 plazas" in lineas[0]


def test_personal_laboral_solo_si_hace_falta_para_distinguirlas():
    dos = componer(ficha("A"), ficha("B", laboral=True, grupo_codigo=None))
    assert dos.count("personal laboral") == 1 and "Ayto. de Lugo · personal laboral · 2 plazas" in dos
    assert "personal laboral" not in componer(ficha("A", titulo="Peón"), ficha("B", laboral=True))
    # Mismos datos, una funcionaria y otra laboral: tampoco se juntan.
    assert "(2 convocatorias)" not in re.sub(
        "<[^>]+>", "", componer(ficha("A"), ficha("B", laboral=True)))


@pytest.mark.parametrize(("organismo", "sale"), [
    ("Gobierno Vasco, Gobernanza, Administración Digital y Autogobierno", "Gobierno Vasco"),
    ("Junta de Castilla y León, Consejería de la Presidencia", "Junta de Castilla y León"),
    ("Consellería de Hacienda y Administración Pública", "Consellería de Hacienda y Administración Pública"),
])
def test_organismo_abreviado(organismo, sale):
    assert f"</a> · {sale} · C1" in componer(ficha(organismo=organismo))


def test_las_juntas_cuentan_todas_si_no_caben():
    fichas = [ficha(f"R{n}-{i}", titulo=f"Peón {n}") for n in range(100) for i in (1, 2)]
    texto = componer(*fichas)
    faltan = int(re.search(r"y (\d+) más en la web: Galicia \1\n", texto)[1])
    assert len(re.findall("convocatoria/", texto)) + faltan == 200


def test_corte_por_turnos():
    fichas = [
        ficha(f"{c[:3]}-{n}", comunidad=None if c == "ESTADO" else c, plazas=n,
              ambito="NACIONAL" if c == "ESTADO" else "LOCAL", titulo=f"Técnico & especialista número {n}")
        for c, cuantas in (("ANDALUCÍA", 60), ("GALICIA", 40), ("ESTADO", 30), ("ARAGÓN", 2))
        for n in range(1, cuantas + 1)
    ]
    texto = componer(*fichas)
    assert telegram.largo_visible(texto) <= telegram.MAX_TEXTO
    grupos = _por_grupo(texto)
    assert list(grupos) == ["Estatales", "Andalucía", "Aragón", "Galicia"]
    # Nadie se queda fuera: la pequeña sale entera y las demás se reparten el resto por igual.
    assert grupos["Aragón"] == ["ARA-2", "ARA-1"]
    cuantas = [len(grupos[g]) for g in ("Estatales", "Andalucía", "Galicia")]
    assert min(cuantas) > 5 and max(cuantas) - min(cuantas) <= 1
    # Dentro de cada una, primero las de más plazas.
    assert grupos["Andalucía"] == [f"AND-{60 - i}" for i in range(cuantas[1])]
    faltan = {"Andalucía": 60 - cuantas[1], "Galicia": 40 - cuantas[2], "Estatales": 30 - cuantas[0]}
    assert (
        f"\n\ny {sum(faltan.values())} más en la web: "
        + ", ".join(f"{g} {n}" for g, n in faltan.items())
        + "\n\n¡Mucho ánimo con el estudio! 💪\n\n"
    ) in texto
    assert texto.endswith("Canal no oficial")
    assert "132 convocatorias nuevas" in texto


def test_corte_por_numero_de_enlaces():
    """Telegram ignora los formatos a partir del centésimo: se perderían los enlaces del pie."""
    texto = componer(*(ficha(f"R{n}", titulo=f"Peón {n}", organismo=None, grupo_codigo=None, plazas=None,
                             cierre=None) for n in range(150)))
    assert texto.count("<a ") + texto.count("<b>") == telegram.MAX_FORMATOS
    assert "más en la web: Galicia" in texto


def test_si_caben_todas_no_se_corta():
    assert "más en la web" not in componer(ficha("A"), ficha("B"))


def test_largo_visible_como_lo_cuenta_telegram():
    assert telegram.largo_visible('<a href="https://x.es">a &amp; b</a>😀') == 7


def test_las_que_no_caben_tambien_quedan_enviadas(entorno):
    entorno.ejecutar(ficha("A"))
    muchas = [ficha(f"N{n}", titulo=f"Peón {n}") for n in range(200)]
    entorno.ejecutar(ficha("A"), *muchas)
    assert "más en la web" in entorno.bot.mensajes[0]["text"]
    assert len(entorno.leida()["enviadas"]) == 201


# --------------------------------------------------------------------------------------- envío


@pytest.mark.parametrize("respuesta", [
    httpx.ConnectError(f"fallo en https://api.telegram.org/bot{TOKEN}/sendMessage"),
    httpx.ConnectTimeout(f"bot{TOKEN}"),
    httpx.Response(401, json={"ok": False, "description": f"Unauthorized {TOKEN} {CANAL}"}),
    httpx.Response(429, text="no es json"),
])
def test_rechazado_queda_pendiente(entorno, respuesta, capsys):
    entorno.ejecutar(ficha("A"))
    entorno.bot.respuesta = respuesta
    assert entorno.ejecutar(ficha("A"), ficha("B")) == 1
    assert len(entorno.bot.mensajes) == 1  # sin reintentos
    assert not entorno.guardar
    assert entorno.leida()["enviadas"] == ["A"]
    # Al día siguiente sale.
    entorno.bot.respuesta = httpx.Response(200, json={"ok": True})
    assert entorno.ejecutar(ficha("A"), ficha("B")) == 0
    assert entorno.leida()["enviadas"] == ["A", "B"]
    salida = "".join(capsys.readouterr())
    assert "::error::" in salida
    assert TOKEN not in salida and CANAL not in salida


@pytest.mark.parametrize("respuesta", [
    httpx.ReadTimeout(f"bot{TOKEN}"),
    httpx.RemoteProtocolError(f"bot{TOKEN}"),
    httpx.Response(502, text="<html>"),
    httpx.Response(200, text="cortado"),
])
def test_en_duda_no_se_reenvia(entorno, respuesta, capsys):
    entorno.ejecutar(ficha("A"))
    capsys.readouterr()
    entorno.bot.respuesta = respuesta
    assert entorno.ejecutar(ficha("A"), ficha("B")) == 0
    assert entorno.guardar
    assert entorno.leida() == {"enviadas": ["A"], "en_duda": ["B"], "fuentes": ["BOE"]}
    entorno.bot.respuesta = httpx.Response(200, json={"ok": True})
    entorno.ejecutar(ficha("A"), ficha("B"))
    assert len(entorno.bot.mensajes) == 1
    salida = "".join(capsys.readouterr())
    assert "::warning::" in salida
    assert TOKEN not in salida


def test_la_clave_no_sale_en_logs_ni_en_la_traza(caplog):
    caplog.set_level(logging.DEBUG)
    for respuesta in (httpx.Response(200, json={"ok": True}), httpx.ReadTimeout(f"bot{TOKEN}")):
        bot = Bot()
        bot.respuesta = respuesta
        try:
            telegram.enviar("hola", token=TOKEN, canal=CANAL, sitio=SITIO,
                            transport=httpx.MockTransport(bot))
        except telegram.EnvioDudoso as exc:
            assert TOKEN not in str(exc)
            assert exc.__suppress_context__
    assert TOKEN not in caplog.text


@pytest.mark.parametrize("falta", ["TELEGRAM_TOKEN", "TELEGRAM_CANAL"])
def test_sin_secretos_avisa_y_no_falla(entorno, monkeypatch, capsys, falta):
    monkeypatch.setenv(falta, "")
    assert entorno.ejecutar(ficha("A")) == 0
    assert entorno.bot.mensajes == []
    assert not entorno.lista.exists()
    assert "::warning::" in capsys.readouterr().out


# ------------------------------------------------------------------------------ prueba y local


def test_prueba_envia_la_ultima_fecha_sin_tocar_la_lista(entorno):
    fichas = [ficha("A", titulo="Vieja", fecha_publicacion="2026-12-23"), ficha("B")]
    assert entorno.ejecutar(*fichas, args=("--enviar", "--prueba")) == 0
    assert [m["chat_id"] for m in entorno.bot.mensajes] == [CANAL_PRUEBA]
    texto = entorno.bot.mensajes[0]["text"]
    assert texto.startswith("<b>PRUEBA</b>\n\n👋 ")
    assert "<b>1 convocatoria nueva</b>" in texto and "📅 24 de diciembre\n" in texto
    assert "Vieja" not in texto
    assert not entorno.lista.exists()
    assert not entorno.guardar


@pytest.mark.parametrize("canal", ["", "  ", CANAL, f" {CANAL.upper()} "])
def test_la_prueba_nunca_va_al_canal_de_verdad(entorno, monkeypatch, capsys, canal):
    monkeypatch.setenv("TELEGRAM_CANAL_PRUEBA", canal)
    assert entorno.ejecutar(ficha(), args=("--enviar", "--prueba")) == 0
    assert entorno.bot.mensajes == []
    salida = capsys.readouterr().out
    assert "::warning::" in salida and "TELEGRAM_CANAL_PRUEBA" in salida and CANAL not in salida


def test_el_mensaje_del_dia_no_necesita_el_canal_de_prueba(entorno, monkeypatch):
    monkeypatch.delenv("TELEGRAM_CANAL_PRUEBA")
    entorno.ejecutar(ficha("A"))
    entorno.ejecutar(ficha("A"), ficha("B"))
    assert [m["chat_id"] for m in entorno.bot.mensajes] == [CANAL]


def test_prueba_que_falla_o_sin_datos(entorno, capsys):
    assert entorno.ejecutar(args=("--enviar", "--prueba")) == 0
    entorno.bot.respuesta = httpx.ReadTimeout(TOKEN)
    assert entorno.ejecutar(ficha(), args=("--enviar", "--prueba")) == 1
    assert TOKEN not in "".join(capsys.readouterr())


def test_en_local_solo_imprime(entorno, capsys):
    assert entorno.ejecutar(ficha(), args=()) == 0
    assert entorno.bot.mensajes == []
    assert capsys.readouterr().out.startswith("👋 ")
    assert entorno.ejecutar(args=()) == 0


def test_enviar_exige_decir_que_hacer_con_la_lista(entorno):
    with pytest.raises(SystemExit):
        entorno.ejecutar(ficha(), args=("--enviar",))
    assert entorno.bot.mensajes == []
