"""Convocatorias que vienen del BOE: clasificación, ficha, cierre estimado, geografía,
vigencia por defecto y actualización programada. Formatos tomados de anuncios reales."""

from __future__ import annotations

import json
import plistlib
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from oposiciones import geografia, programar
from oposiciones.cache import Cache
from oposiciones.cli import app
from oposiciones.http import Fetcher, set_default_transport
from oposiciones.normalize import today
from oposiciones.plazos import (
    PLAZO_ESTIMADO,
    cierre_estimado,
    cierre_estimado_meses,
    festivos_nacionales,
)
from oposiciones.providers import boe_convocatorias as bc
from oposiciones.providers.pag import compact

# --- qué es una convocatoria nueva ---------------------------------------------------------


@pytest.mark.parametrize(
    ("titulo", "nueva"),
    [
        ("Resolución de 20 de noviembre de 2026, del Ayuntamiento de Utebo (Zaragoza), "
         "referente a la convocatoria para proveer varias plazas.", True),
        ("Resolución 430/38459/2026, de 17 de noviembre, de la Subsecretaría, por la que se "
         "convoca proceso selectivo para ingreso en el Cuerpo de Ingenieros Técnicos.", True),
        ("Resolución de 27 de noviembre de 2026, de la Universidad de Granada, por la que se "
         "convoca proceso selectivo para ingreso en la Escala Auxiliar.", True),
        ("Resolución de 2 de noviembre de 2026, de la Universitat de València, por la que se "
         "convocan pruebas selectivas para la provisión de plazas.", True),
        ("Resolución de 27 de noviembre de 2026, de la Universidad de Zaragoza, por la que se "
         "publica la convocatoria de proceso selectivo para ingreso, por el sistema general de "
         "acceso libre, en la Escala de Oficiales de Laboratorio y Talleres.", True),
        ("Resolución de 16 de diciembre de 2026, de la Universidad de La Laguna, por la que se "
         "publica convocatoria de proceso selectivo para ingreso, por el sistema general de "
         "acceso libre y promoción interna, en la Escala de Gestión.", True),
        ("Resolución de 26 de noviembre de 2026, de la Consejería de Educación, por la que se "
         "publica la convocatoria del procedimiento selectivo de ingreso al Cuerpo de "
         "Maestros.", True),
        # No son convocatorias nuevas de acceso:
        ("Resolución de 27 de noviembre de 2026, de la Universidad de Zaragoza, por la que se "
         "publica la rectificación del proceso selectivo para ingreso en la Escala de Técnicos "
         "Superiores de Idiomas.", False),
        ("Resolución de 1 de diciembre de 2026, del Consorcio Provincial de Bomberos, de "
         "corrección de errores de la de 23 de noviembre, referente a la convocatoria para "
         "proveer una plaza.", False),
        ("Resolución de 30 de noviembre de 2026, de la Diputación Provincial de Cuenca, "
         "referente a la convocatoria para proveer puestos de trabajo por el sistema de libre "
         "designación.", False),
        ("Resolución de 22 de noviembre de 2026, de la Subsecretaría, por la que se convoca la "
         "provisión de puesto de trabajo por el sistema de libre designación.", False),
        ("Orden PJC/1289/2026, por la que se publica la relación de plazas correspondientes "
         "al ámbito del Ministerio.", False),
        ("Resolución por la que se aprueba la relación de personas admitidas.", False),
    ],
)
def test_es_convocatoria_nueva(titulo, nueva):
    assert bc.es_convocatoria_nueva({"titulo": titulo}) is nueva


# --- ficha a partir del anuncio ------------------------------------------------------------

ANUNCIO_LOCAL = "\n\n".join([
    "En el «Boletín Oficial de Bizkaia» número 228, de 26 de noviembre de 2026, se han "
    "publicado las bases que han de regir la convocatoria para proveer:",
    "Una plaza de Técnico o Técnica Superior de Prevención de Riesgos Laborales, perteneciente "
    "a la escala de Administración Especial, por el sistema de oposición, en turno libre.",
    "Dos plazas de Técnico o Técnica Superior de Igualdad, pertenecientes a la escala de "
    "Administración Especial, por el sistema de concurso-oposición.",
    "Cuatro plazas de Traductor o Traductora Euskera-Castellano, pertenecientes a la escala de "
    "Administración Especial.",
    "El plazo de presentación de solicitudes será de veinte días hábiles a contar desde el "
    "siguiente al de la publicación de esta resolución en el «Boletín Oficial del Estado».",
])


def _item(titulo, departamento="ADMINISTRACIÓN LOCAL", boe_id="BOE-A-2026-25323"):
    return {"boe_id": boe_id, "titulo": titulo, "departamento": departamento,
            "epigrafe": "Personal funcionario y laboral", "url_html": f"https://boe/{boe_id}",
            "url_pdf": f"https://boe/{boe_id}.pdf"}


def test_registro_anuncio_local():
    item = _item("Resolución de 26 de noviembre de 2026, de la Diputación Foral de Bizkaia, "
                 "referente a la convocatoria para proveer varias plazas.")
    r = bc.registro(item, {"texto": ANUNCIO_LOCAL}, date(2026, 12, 1))
    assert r["referencia"] == "BOE-A-2026-25323" and r["boe_id"] == "BOE-A-2026-25323"
    assert r["organismo"] == "Diputación Foral de Bizkaia"
    assert r["ambito"] == "LOCAL"
    assert r["plazas"]["convocadas"] == 7  # 1 + 2 + 4
    assert r["titulo"].startswith("Técnico o Técnica Superior de Prevención de Riesgos Laborales;")
    assert "Traductor o Traductora Euskera-Castellano" in r["titulo"]
    plazo = r["plazos"][0]
    assert plazo["plazo_id"] == PLAZO_ESTIMADO
    # Contado a mano: 2-4, 7, 9-11, 14-18, 21-24 y 28-31 de diciembre (sin el 8 ni el 25).
    assert (plazo["inicio"], plazo["fin"]) == ("2026-12-02", "2026-12-31")
    assert plazo["mas_informacion"].startswith("Estimado: 20 días hábiles")
    assert r["raw"]["fuente"] == "BOE"


@pytest.mark.parametrize(
    ("titulo", "organismo", "provincia", "comunidad"),
    [
        ("Resolución de 20 de noviembre de 2026, del Ayuntamiento de Utebo (Zaragoza), "
         "referente a la convocatoria para proveer varias plazas.",
         "Ayuntamiento de Utebo", "ZARAGOZA", "ARAGÓN"),
        ("Resolución de 11 de noviembre de 2026, del Ayuntamiento de Calp (Alicante/Alacant), "
         "referente a la convocatoria para proveer una plaza.",
         "Ayuntamiento de Calp", "ALICANTE", "COMUNITAT VALENCIANA"),
        ("Resolución de 23 de noviembre de 2026, del Ayuntamiento de Son Servera (Illes "
         "Balears), referente a la convocatoria para proveer varias plazas.",
         "Ayuntamiento de Son Servera", "BALEARS (ILLES)", "BALEARS, ILLES"),
        ("Resolución de 13 de noviembre de 2026, del Ayuntamiento de Vic (Barcelona), "
         "Organismo Autónomo Xarxa de Serveis Urbans, referente a la convocatoria para "
         "proveer una plaza.", "Ayuntamiento de Vic", "BARCELONA", "CATALUÑA"),
        # Sin paréntesis: la provincia sale del nombre del organismo.
        ("Resolución de 20 de noviembre de 2026, del Ayuntamiento de Palencia, referente a "
         "la convocatoria para proveer varias plazas.",
         "Ayuntamiento de Palencia", "PALENCIA", "CASTILLA Y LEÓN"),
        ("Resolución de 30 de noviembre de 2026, de la Diputación Provincial de Cuenca, "
         "referente a la convocatoria para proveer una plaza.",
         "Diputación Provincial de Cuenca", "CUENCA", "CASTILLA-LA MANCHA"),
        ("Resolución de 14 de octubre de 2026, de la Mancomunitat de Municipis de la Safor "
         "(Valencia/València), referente a la convocatoria para proveer una plaza.",
         "Mancomunitat de Municipis de la Safor", "VALENCIA", "COMUNITAT VALENCIANA"),
        ("Resolución de 22 de octubre de 2026, del Consejo Insular de Formentera (Illes "
         "Balears), referente a la convocatoria para proveer varias plazas.",
         "Consejo Insular de Formentera", "BALEARS (ILLES)", "BALEARS, ILLES"),
        ("Resolución de 30 de noviembre de 2026, del Consorcio Provincial contra Incendios e "
         "Salvamento da Coruña, referente a la convocatoria para proveer una plaza.",
         "Consorcio Provincial contra Incendios e Salvamento da Coruña", "A CORUÑA", "GALICIA"),
        ("Resolución de 2 de noviembre de 2026, Ayuntamiento de Valls, Patronato Municipal de "
         "Deportes (Tarragona), referente a la convocatoria para proveer una plaza.",
         "Ayuntamiento de Valls", "TARRAGONA", "CATALUÑA"),
    ],
)
def test_organismo_y_provincia_del_titulo(titulo, organismo, provincia, comunidad):
    r = bc.registro(_item(titulo), {"texto": "Una plaza de Peón."}, date(2026, 12, 1))
    assert (r["organismo"], r["provincia"], r["comunidad"]) == (organismo, provincia, comunidad)


def test_organismo_con_presidencia_de_agencia():
    item = _item(
        "Resolución de 21 de octubre de 2026, de la Presidencia de la Agencia Estatal de "
        "Administración Tributaria, por la que se convocan procesos selectivos.",
        departamento="MINISTERIO DE HACIENDA",
    )
    r = bc.registro(item, {"texto": "Sin datos."}, date(2026, 10, 22))
    assert r["organismo"] == "Presidencia de la Agencia Estatal de Administración Tributaria"
    assert r["ambito"] == "NACIONAL"


def test_registro_estatal_y_autonomico():
    estatal = _item("Resolución 430/38459/2026, de 17 de noviembre, de la Subsecretaría, por la "
                    "que se convoca proceso selectivo para ingreso, por el sistema general de "
                    "acceso libre, en el Cuerpo de Ingenieros Técnicos de Arsenales de la Armada.",
                    departamento="MINISTERIO DE DEFENSA", boe_id="BOE-A-2026-24731")
    texto = ("Se convoca proceso selectivo para cubrir 79 plazas del Cuerpo, subgrupo A2. "
             "Las personas interesadas dispondrán de un plazo de presentación de solicitudes de "
             "veinte días hábiles contados a partir del día siguiente.")
    r = bc.registro(estatal, {"texto": texto}, date(2026, 11, 25))
    assert r["ambito"] == "NACIONAL" and r["organismo"] == "Ministerio de Defensa"
    assert r["titulo"] == "Cuerpo de Ingenieros Técnicos de Arsenales de la Armada"
    assert (r["plazas"]["convocadas"], r["grupo_codigo"]) == (79, "A2")
    assert r["plazos"][0]["fin"] == "2026-12-24"  # contado a mano: salta el 8 de diciembre

    autonomica = _item("Resolución de 3 de noviembre, por la que se convoca proceso selectivo "
                       "para ingreso en la Escala Técnica.",
                       departamento="COMUNIDAD AUTÓNOMA DE ARAGÓN", boe_id="BOE-A-2026-2")
    r = bc.registro(autonomica, {"texto": "Sin datos."}, date(2026, 11, 25))
    assert (r["ambito"], r["comunidad"], r["provincia"]) == ("AUTONÓMICO", "ARAGÓN", "")
    assert r["plazos"] == []  # sin plazo en el texto no se inventa uno


def test_compact_marca_fuente_y_cierre_estimado():
    item = _item("Resolución, del Ayuntamiento de Utebo (Zaragoza), referente a la "
                 "convocatoria para proveer una plaza.")
    r = bc.registro(item, {"texto": ANUNCIO_LOCAL}, date(2026, 12, 1))
    r["cierre"] = r["plazos"][0]["fin"]
    data = compact(r)
    assert data["fuente"] == "BOE" and data["cierre_estimado"] is True
    pag = compact({"referencia": "223601", "plazos": [{"plazo_id": "1", "fin": "2027-01-01"}],
                   "cierre": "2027-01-01"})
    assert pag["fuente"] == "PAG" and pag["cierre_estimado"] is False


def _registro_boe(publicado: date | None = None) -> dict:
    item = _item("Resolución de 26 de noviembre de 2026, de la Diputación Foral de Bizkaia, "
                 "referente a la convocatoria para proveer varias plazas.")
    return bc.registro(item, {"texto": ANUNCIO_LOCAL}, publicado or today())


def test_detalle_de_una_convocatoria_del_boe(built_index, records_today, tmp_path):
    registro = _registro_boe()
    built_index.rebuild([*records_today, registro], {"name": "test"})
    result = CliRunner().invoke(
        app,
        ["--cache-dir", str(tmp_path), "--data-dir", str(tmp_path / "data"),
         "ver", registro["referencia"]],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["referencia"] == registro["referencia"]
    assert registro["referencia"].startswith("BOE-A-")
    assert payload["organismo"] == "Diputación Foral de Bizkaia"
    assert payload["fuente"] == "BOE"
    assert payload["cierre_estimado"] is True
    assert payload["plazos"][0]["plazo_id"] == PLAZO_ESTIMADO


def test_plazos_marca_el_cierre_estimado(built_index, records_today):
    registro = _registro_boe()
    built_index.rebuild([*records_today, registro], {"name": "test"})
    rows = built_index.plazos(dias=400, solo_abiertos=False)
    fila = next(r for r in rows if r["referencia"] == registro["referencia"])
    assert fila["fuente"] == "BOE" and fila["cierre_estimado"] is True
    assert all(r["cierre_estimado"] is False for r in rows if r["fuente"] == "PAG")


# --- cierre estimado y geografía --------------------------------------------------------------


def test_festivos_nacionales_con_semana_santa():
    assert date(2026, 4, 3) in festivos_nacionales(2026)   # Viernes Santo 2026
    assert date(2027, 3, 26) in festivos_nacionales(2027)  # Viernes Santo 2027
    assert date(2026, 12, 8) in festivos_nacionales(2026)


@pytest.mark.parametrize(
    ("publicado", "dias", "tipo", "fin"),
    [
        (date(2026, 12, 5), 20, "hábiles", date(2027, 1, 7)),     # 8 dic, Navidad, Año Nuevo, Reyes
        (date(2026, 12, 5), 20, "naturales", date(2026, 12, 25)),  # 25 dic: sin prorrogar
        (date(2026, 11, 25), 20, "hábiles", date(2026, 12, 24)),
        (date(2026, 3, 27), 5, "hábiles", date(2026, 4, 6)),       # salta el Viernes Santo
        (date(2026, 1, 2), 10, "naturales", date(2026, 1, 12)),    # acaba en lunes
        (date(2025, 11, 3), 20, "naturales", date(2025, 11, 23)),  # domingo: el PAG da el 23
    ],
)
def test_cierre_estimado(publicado, dias, tipo, fin):
    assert cierre_estimado(publicado, dias, tipo) == fin


def test_cierre_estimado_con_prorroga_legal():
    # Art. 30.5: el plazo que acaba en inhábil se prorroga al primer hábil siguiente.
    assert cierre_estimado(date(2026, 12, 5), 20, "naturales", prorroga=True) == date(2026, 12, 28)
    assert cierre_estimado(date(2025, 11, 3), 20, "naturales", prorroga=True) == date(2025, 11, 24)
    # En hábiles no cambia nada: el último día ya es hábil.
    assert cierre_estimado(date(2026, 11, 25), 20, "hábiles", prorroga=True) == date(2026, 12, 24)


@pytest.mark.parametrize(
    ("publicado", "meses", "fin"),
    [
        (date(2026, 11, 20), 1, date(2026, 12, 20)),  # 20-12 es domingo: sin prorrogar
        (date(2026, 8, 31), 1, date(2026, 9, 30)),    # septiembre no tiene 31: último día
        (date(2026, 11, 30), 2, date(2027, 1, 30)),   # 30-1 sábado: sin prorrogar
        (date(2026, 11, 25), 1, date(2026, 12, 25)),  # 25-12 festivo: sin prorrogar
    ],
)
def test_cierre_estimado_meses(publicado, meses, fin):
    assert cierre_estimado_meses(publicado, meses) == fin


def test_cierre_estimado_meses_con_prorroga_legal():
    assert cierre_estimado_meses(date(2026, 11, 20), 1, prorroga=True) == date(2026, 12, 21)
    assert cierre_estimado_meses(date(2026, 11, 25), 1, prorroga=True) == date(2026, 12, 28)


def test_cierre_estimado_meses_rechaza_cero():
    with pytest.raises(ValueError):
        cierre_estimado_meses(date(2026, 1, 1), 0)


def test_cierre_estimado_rechaza_cero():
    with pytest.raises(ValueError):
        cierre_estimado(date(2026, 1, 1), 0, "hábiles")


def test_geografia():
    assert geografia.provincia("Castellón/Castelló") == "CASTELLÓN"
    assert geografia.provincia("Araba/Álava") == "ARABA/ÁLAVA"
    assert geografia.provincia("Marte") is None and geografia.provincia(None) is None
    assert geografia.comunidad_de("GIRONA") == "CATALUÑA"
    assert geografia.comunidad_de_departamento("COMUNIDAD AUTÓNOMA DEL PAÍS VASCO") == "PAÍS VASCO"
    assert geografia.comunidad_de_departamento("COMUNIDAD DE MADRID") == "MADRID, COMUNIDAD DE"
    assert geografia.comunidad_de_departamento("UNIVERSIDADES") is None
    assert set(geografia.PROVINCIAS) >= {"GIRONA", "LLEIDA", "TARRAGONA", "OURENSE"}
    assert len(geografia.PROVINCIAS) == 52
    assert geografia.provincia("Las Palmas de Gran Canaria") == "LAS PALMAS"
    assert geografia.provincia("Mallorca") == "BALEARS (ILLES)"
    assert geografia.provincia("Vitoria-Gasteiz") == "ARABA/ÁLAVA"
    assert geografia.provincia("Santiago de Compostela") == "A CORUÑA"


# --- sincronización con un BOE simulado ----------------------------------------------------------

def _sumario(items):
    return json.dumps({"status": {"code": "200"}, "data": {"sumario": {"diario": [{
        "metadatos": {"fecha_publicacion": "20261201"},
        "seccion": [{"codigo": "2B", "departamento": [{"nombre": "ADMINISTRACIÓN LOCAL",
                     "epigrafe": [{"nombre": "Personal", "item": items}]}]}]}]}}}).encode()


def _doc(boe_id, texto):
    return f"""<?xml version="1.0" encoding="UTF-8"?><documento><metadatos>
<identificador>{boe_id}</identificador><departamento>Administración Local</departamento>
<fecha_disposicion>20261125</fecha_disposicion><fecha_publicacion>20261201</fecha_publicacion>
<titulo>T</titulo></metadatos><texto><p>{texto}</p></texto></documento>""".encode()


def test_sincronizar(tmp_path):
    items = [
        {"identificador": "BOE-A-2026-1", "titulo": "Resolución, del Ayuntamiento de Utebo "
         "(Zaragoza), referente a la convocatoria para proveer una plaza."},
        {"identificador": "BOE-A-2026-2", "titulo": "Resolución, del Ayuntamiento de Calp "
         "(Alicante/Alacant), referente a la convocatoria para proveer una plaza."},
        {"identificador": "BOE-A-2026-3", "titulo": "Corrección de errores, referente a la "
         "convocatoria para proveer una plaza."},
    ]

    def handler(request):
        url = str(request.url)
        if url.endswith("/20261201"):
            return httpx.Response(200, content=_sumario(items))
        if "/sumario/" in url:
            return httpx.Response(404, content=b"{}")
        boe_id = url.split("id=")[-1]
        return httpx.Response(200, content=_doc(boe_id, "Una plaza de Peón. El plazo será de "
                                                        "veinte días naturales."))

    set_default_transport(httpx.MockTransport(handler))
    try:
        progreso = []
        registros, avisos = bc.sincronizar(
            Fetcher(Cache(tmp_path), pacing=0), date(2026, 11, 30), date(2026, 12, 2),
            conocidos={"BOE-A-2026-2"}, progreso=lambda n, t: progreso.append((n, t)),
        )
    finally:
        set_default_transport(None)
    assert [r["referencia"] for r in registros] == ["BOE-A-2026-1"]  # el 2 ya está en el PAG
    assert registros[0]["plazos"][0]["fin"] == "2026-12-21"
    assert avisos == [] and progreso == [(1, 1)]


def test_sincronizar_avisa_si_el_boe_falla(tmp_path):
    set_default_transport(httpx.MockTransport(lambda r: httpx.Response(500, content=b"no")))
    try:
        registros, avisos = bc.sincronizar(
            Fetcher(Cache(tmp_path), pacing=0), date(2026, 12, 1), date(2026, 12, 2), set()
        )
    finally:
        set_default_transport(None)
    assert registros == []
    assert len(avisos) == 2
    assert "no se pudo leer el BOE del 2026-12-01" in avisos[0]


def test_sincronizar_sigue_si_un_dia_falla(tmp_path):
    items = [{"identificador": "BOE-A-2026-1", "titulo": "Resolución, del Ayuntamiento de "
              "Utebo (Zaragoza), referente a la convocatoria para proveer una plaza."}]

    def handler(request):
        url = str(request.url)
        if url.endswith("/20261201"):
            return httpx.Response(500, content=b"no")
        if url.endswith("/20261202"):
            return httpx.Response(200, content=_sumario(items))
        if "/sumario/" in url:
            return httpx.Response(404, content=b"{}")
        boe_id = url.split("id=")[-1]
        return httpx.Response(200, content=_doc(boe_id, "Una plaza de Peón. El plazo será de "
                                                        "veinte días naturales."))

    set_default_transport(httpx.MockTransport(handler))
    try:
        registros, avisos = bc.sincronizar(
            Fetcher(Cache(tmp_path), pacing=0), date(2026, 12, 1), date(2026, 12, 2), set()
        )
    finally:
        set_default_transport(None)
    assert [r["referencia"] for r in registros] == ["BOE-A-2026-1"]
    assert len(avisos) == 1 and "2026-12-01" in avisos[0]


def test_sincronizar_ignora_una_ficha_que_falla(monkeypatch, tmp_path):
    items = [{"identificador": "BOE-A-2026-1", "titulo": "Resolución, del Ayuntamiento de "
              "Utebo (Zaragoza), referente a la convocatoria para proveer una plaza."}]
    original = bc.registro

    def falla(item, documento, publicado):
        raise RuntimeError("boom")

    monkeypatch.setattr(bc, "registro", falla)
    set_default_transport(httpx.MockTransport(lambda r: (
        httpx.Response(200, content=_sumario(items)) if str(r.url).endswith("/20261201")
        else httpx.Response(404, content=b"{}") if "/sumario/" in str(r.url)
        else httpx.Response(200, content=_doc("BOE-A-2026-1", "Una plaza de Peón."))
    )))
    try:
        registros, avisos = bc.sincronizar(
            Fetcher(Cache(tmp_path), pacing=0), date(2026, 12, 1), date(2026, 12, 1), set()
        )
    finally:
        set_default_transport(None)
        monkeypatch.setattr(bc, "registro", original)
    assert registros == []
    assert avisos == ["no se pudo interpretar BOE-A-2026-1 (RuntimeError)"]


# --- vigentes por defecto ----------------------------------------------------------------------


def test_buscar_por_defecto_solo_vigentes(built_index, tmp_path, records_today):
    hoy = today()
    viejo = dict(records_today[0], referencia="9001", fecha_publicacion="2023-05-01",
                 plazos=[{"plazo_id": "x", "inicio": "2023-05-02", "fin": "2023-06-01"}])
    sin_plazo_reciente = dict(records_today[0], referencia="9002", plazos=[],
                              fecha_publicacion=(hoy - timedelta(days=10)).isoformat())
    sin_plazo_viejo = dict(records_today[0], referencia="9003", plazos=[],
                           fecha_publicacion=(hoy - timedelta(days=200)).isoformat())
    built_index.rebuild([*records_today, viejo, sin_plazo_reciente, sin_plazo_viejo],
                        {"name": "test"})

    def refs(*args):
        result = CliRunner().invoke(app, ["--cache-dir", str(built_index.path.parent),
                                          "--data-dir", str(tmp_path / "d"), "buscar", *args,
                                          "--limit", "50"])
        assert result.exit_code == 0, result.output
        return {c["referencia"] for c in json.loads(result.stdout)["convocatorias"]}

    vigentes = refs()
    assert {"1001", "1002", "1003", "9002"} <= vigentes
    assert not {"9001", "9003"} & vigentes
    assert {"9001", "9003"} <= refs("--historico")


# --- actualización programada --------------------------------------------------------------


def test_programar_en_macos(tmp_path):
    llamadas = []
    resultado = programar.programar(
        tmp_path / "cache", tmp_path / "data", 7, 30, sistema="darwin", home=tmp_path,
        ejecutar=lambda args: llamadas.append(args) or type("R", (), {"returncode": 0})(),
    )
    assert resultado["programado"] is True and resultado["hora"] == "07:30"
    datos = plistlib.loads(Path(resultado["plist"]).read_bytes())
    assert datos["Label"] == programar.ETIQUETA
    assert datos["StartCalendarInterval"] == {"Hour": 7, "Minute": 30}
    assert datos["ProgramArguments"][-2:] == ["actualizar", "--seguimientos"]
    assert "--cache-dir" in datos["ProgramArguments"]
    assert [a[1] for a in llamadas] == ["bootout", "bootstrap"]
    assert programar.estado(home=tmp_path) == {"programado": True, "plist": resultado["plist"],
                                               "hora": "07:30"}

    quitado = programar.desprogramar(sistema="darwin", home=tmp_path, ejecutar=llamadas.append)
    assert quitado["eliminado"] is True and not Path(resultado["plist"]).exists()
    assert programar.estado(home=tmp_path) == {"programado": False}


def test_programar_en_linux_solo_da_la_linea_de_cron(tmp_path):
    resultado = programar.programar(tmp_path / "c", tmp_path / "d", 6, 5, sistema="linux",
                                    home=tmp_path, ejecutar=lambda a: pytest.fail("no ejecutar"))
    assert resultado["programado"] is False
    assert resultado["cron"].startswith("5 6 * * * ")
    assert "actualizar' '--seguimientos'" in resultado["cron"]
    assert not programar.ruta_plist(tmp_path).exists()


@pytest.mark.parametrize("hora", ["7", "25:00", "07:61", "siete"])
def test_cli_programar_hora_invalida(tmp_path, hora):
    result = CliRunner().invoke(app, ["--cache-dir", str(tmp_path / "c"), "--data-dir",
                                      str(tmp_path / "d"), "actualizar", "--programar",
                                      "--hora", hora])
    assert result.exit_code == 2
