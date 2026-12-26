"""Formatos de anuncio del BOE encontrados al revisar 45 días (octubre-diciembre de 2026):
plazos que cuentan desde otro boletín, fechas explícitas, totales de plazas, grupos que dice el
anuncio, reaperturas y rectificaciones, organismos dependientes."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from oposiciones.providers import boe_convocatorias as bc
from oposiciones.providers.pag import compact

PUBLICADO = date(2026, 11, 25)  # miércoles


def _item(titulo: str = "Resolución de 20 de noviembre de 2026, del Ayuntamiento de Vic "
                        "(Barcelona), referente a la convocatoria para proveer una plaza.",
          departamento: str = "ADMINISTRACIÓN LOCAL") -> dict[str, Any]:
    return {"boe_id": "BOE-A-2026-1", "titulo": titulo, "departamento": departamento}


def _registro(texto: str, **item: Any) -> dict[str, Any]:
    return bc.registro(_item(**item), {"texto": texto}, PUBLICADO)


PLAZA = ("Una plaza de Auxiliar Administrativo/a, perteneciente a la escala de Administración "
         "General, subescala Auxiliar, por el sistema de oposición, en turno libre.")


# --- desde cuándo cuenta el plazo -------------------------------------------------------------


def test_plazo_desde_el_boe():
    r = _registro(PLAZA + "\n\nEl plazo de presentación de solicitudes será de veinte días "
                  "hábiles a contar desde el siguiente al de la publicación de esta resolución en "
                  "el «Boletín Oficial del Estado».")
    assert r["raw"]["plazo_desde"] == "BOE"
    assert r["plazos"][0]["inicio"] == "2026-11-26"
    assert "publicación en el BOE" in r["plazos"][0]["mas_informacion"]


def test_plazo_desde_otro_boletin_con_fecha():
    # 24740: contaba desde el BOCM (10-09) y el índice lo daba por abierto hasta diciembre.
    texto = ("En el «Boletín Oficial de la Comunidad de Madrid» número 216, de 10 de septiembre "
             "de 2026, se han publicado las bases que han de regir la convocatoria para proveer:"
             "\n\n" + PLAZA + "\n\nEl plazo de presentación de solicitudes será de veinte días "
             "hábiles a contar desde el siguiente al de la publicación en el «Boletín Oficial de "
             "la Comunidad de Madrid».")
    r = _registro(texto)
    assert r["raw"]["plazo_desde"] == "2026-09-10"
    assert r["plazos"][0]["inicio"] == "2026-09-11"
    assert r["plazos"][0]["fin"] == "2026-10-08"  # 20 días hábiles desde el 11-09
    assert "«Boletín Oficial de la Comunidad de Madrid»" in r["plazos"][0]["mas_informacion"]


def test_plazo_desde_otro_boletin_con_de_fecha():
    texto = ("Que en el «Boletín Oficial del País Vasco» de fecha 23 de noviembre de 2026 se "
             "publicará la Orden. Que el plazo de presentación de solicitudes será de veinte "
             "días hábiles contados a partir del día siguiente al de la publicación de la "
             "convocatoria en el «Boletín Oficial del País Vasco».")
    assert _registro(texto)["raw"]["plazo_desde"] == "2026-11-23"


def test_plazo_desde_otro_boletin_sin_fecha_no_se_estima():
    texto = (PLAZA + "\n\nEl plazo de presentación de solicitudes será de veinte días hábiles "
             "a contar desde el siguiente al de la publicación en el «Diari Oficial de la "
             "Generalitat de Catalunya».")
    r = _registro(texto)
    assert r["raw"]["plazo"] == {"dias": 20, "tipo": "hábiles"}
    assert r["raw"]["plazo_desde"] is None and r["plazos"] == []


def test_ultima_publicacion_cuenta_desde_el_boe():
    texto = (PLAZA + "\n\nEl plazo de presentación de solicitudes será de veinte días hábiles "
             "a contar desde el siguiente al de la última publicación en el «Diari Oficial de "
             "la Generalitat de Catalunya» o en el «Boletín Oficial del Estado».")
    assert _registro(texto)["raw"]["plazo_desde"] == "BOE"


def test_plazo_en_meses_desde_otro_boletin():
    texto = ("En el «Boletín Oficial de la Provincia de Teruel» número 207, de 28 de octubre de "
             "2026, se han publicado las bases.\n\nEl plazo de presentación de solicitudes será "
             "de un mes a contar desde el siguiente al de la publicación en el «Boletín Oficial "
             "de la Provincia de Teruel».")
    r = _registro(texto)
    assert r["raw"]["plazo"] == {"meses": 1} and r["raw"]["plazo_desde"] == "2026-10-28"
    # 28-11 es sábado: se da el día sin prorrogar (la ley lo llevaría al lunes 30).
    assert r["plazos"][0]["fin"] == "2026-11-28"


# --- fechas explícitas y total de plazas (convocatorias docentes) ------------------------------


@pytest.mark.parametrize(
    ("frase", "inicio", "fin"),
    [
        ("El plazo de presentación de solicitudes es del 28 de octubre al 16 de noviembre de "
         "2026, ambos inclusive.", "2026-10-28", "2026-11-16"),
        ("El plazo para la presentación de solicitudes de participación es del 19 de noviembre "
         "al 2 de diciembre de 2026, ambos incluidos.", "2026-11-19", "2026-12-02"),
        ("El plazo de presentación de solicitudes es el comprendido entre los días 19 de "
         "noviembre y 18 de diciembre 2026, ambos inclusive.", "2026-11-19", "2026-12-18"),
        ("El plazo de presentación de solicitudes es de diez días hábiles, que se inicia el día 7 "
         "de enero de 2027 y finaliza el día 20 de enero de 2027, ambos incluidos.",
         "2027-01-07", "2027-01-20"),
    ],
)
def test_plazo_con_fechas(frase, inicio, fin):
    r = _registro("El número de plazas convocadas es de 1.140. " + frase,
                  departamento="COMUNIDAD AUTÓNOMA DE CATALUÑA",
                  titulo="Resolución de 16 de noviembre de 2026, de la Dirección General, por "
                         "la que se publica la convocatoria de concurso oposición.")
    assert r["raw"]["plazo"] == {"inicio": inicio, "fin": fin}
    assert r["raw"]["plazo_desde"] == "fechas"
    assert (r["plazos"][0]["inicio"], r["plazos"][0]["fin"]) == (inicio, fin)
    assert r["plazas"]["convocadas"] == 1140
    r["cierre"] = fin
    assert compact(r)["cierre_estimado"] is False  # fechas del anuncio: no es una estimación


def test_total_de_plazas_antes_que_el_primer_numero():
    texto = ("El número de plazas convocadas es de 1.140. La distribución es: Cuerpo de "
             "profesores de enseñanza secundaria: 946 plazas. Cuerpo de maestros: 168 plazas.")
    assert bc._total_plazas(texto) == 1140
    assert bc._total_plazas("En ejecución de la sentencia, se convocan 222 plazas.") == 222
    assert bc._total_plazas("Una plaza de Conserje.") is None


def test_el_plazo_para_resolver_no_es_el_de_solicitudes():
    """Universidad Politécnica de Cartagena, BOE-A-2026-27097: salía un cierre a seis meses."""
    resolver = ("1.6 El plazo máximo para resolver el proceso selectivo no podrá exceder de seis "
                "meses, a contar desde la finalización del plazo de presentación de solicitudes. ")
    solicitudes = ("3.3 El plazo de presentación de solicitudes será de quince días hábiles contados "
                   "a partir del siguiente al de la publicación de esta convocatoria en el «Boletín "
                   "Oficial del Estado».")
    opciones = {"departamento": "UNIVERSIDADES",
                "titulo": "Resolución de 10 de diciembre de 2026, de la Universidad Politécnica de "
                          "Cartagena, por la que se convocan pruebas selectivas."}
    r = _registro(resolver + solicitudes, **opciones)
    assert r["raw"]["plazo"] == {"dias": 15, "tipo": "hábiles"}
    assert len(r["plazos"]) == 1
    assert _registro(resolver, **opciones)["plazos"] == []


def test_fechas_imposibles_no_dan_plazo():
    assert bc._plazo_por_fechas("El plazo de presentación de solicitudes es del 30 de "
                                "noviembre al 2 de noviembre de 2026.", PUBLICADO) is None
    assert bc._fecha("31", "febrero", "2026", PUBLICADO) is None


# --- grupo que dice el anuncio -------------------------------------------------------------


def test_grupo_del_anuncio_solo_si_es_explicito():
    # Navarra: la "titulación" detectada era la frase del boletín y daba C2 (confianza 0,55).
    assert bc._grupos_del_anuncio({"grupo": {"valor": "C2", "confianza": 0.55,
                                             "evidencia": "«En el Boletín…»"}}) == []
    assert bc._grupos_del_anuncio({}) == []


def test_grupo_del_anuncio_encadenado():
    evidencia = ("se convocan 222 plazas que corresponden al Grupo A subgrupo A1 (Cuerpo de "
                 "Profesores de Enseñanza Secundaria) y A2 (Cuerpo de Maestras y Maestros).")
    grupos = bc._grupos_del_anuncio({"grupo": {"valor": "A1", "confianza": 0.85,
                                               "evidencia": evidencia}})
    assert grupos == ["A1", "A2"]
    r = _registro(evidencia, departamento="COMUNIDAD AUTÓNOMA DEL PAÍS VASCO",
                  titulo="Resolución, por la que se publica la convocatoria del proceso "
                         "excepcional de estabilización.")
    assert r["grupo_codigo"] is None
    assert r["raw"]["grupo_origen"] == "anuncio" and r["raw"]["grupos"] == ["A1", "A2"]


# --- reaperturas, rectificaciones y anuncios que no son convocatorias ---------------------------


REAPERTURA = (
    "En el «Boletín Oficial del Estado» número 161, de 3 de julio de 2026 (BOE-A-2026-14464), se "
    "ha publicado la Resolución de 29 de junio de 2026, referente a la convocatoria para proveer "
    "una plaza.\n\nEn el «Boletín Oficial de la Provincia de Las Palmas» número 134, de 9 de "
    "noviembre de 2026, se ha publicado anuncio de rectificación de dichas bases.\n\nSe abre un "
    "nuevo plazo de presentación de instancias, exclusivamente para las plazas o puestos objeto "
    "de esta rectificación, de veinte días hábiles a partir del siguiente a la publicación de la "
    "presente resolución en el «Boletín Oficial del Estado»."
)


def test_reapertura_se_marca():
    r = _registro(REAPERTURA)
    assert r["raw"]["reapertura"] is True
    assert r["observaciones"].startswith("Reapertura del plazo")
    assert r["raw"]["plazo_desde"] == "BOE"
    assert _registro(PLAZA)["raw"]["reapertura"] is False


def test_sincronizar_omite_rectificaciones_sin_plazo(monkeypatch):
    solo_rectificacion = REAPERTURA.split("\n\nSe abre")[0]
    textos = {"BOE-A-1": solo_rectificacion, "BOE-A-2": REAPERTURA}
    items = [{"boe_id": i, "titulo": "Resolución, del Ayuntamiento de X (Las Palmas), "
                                     "referente a la convocatoria para proveer una plaza."}
             for i in textos]
    monkeypatch.setattr(bc.boe, "fetch_sumario", lambda f, d: _Sumario())
    monkeypatch.setattr(bc.boe, "items", lambda s: items)
    monkeypatch.setattr(bc.boe, "fetch_document", lambda f, i: {"texto": textos[i]})
    registros, _ = bc.sincronizar(None, date(2026, 12, 1), date(2026, 12, 1), set())  # type: ignore[arg-type]
    assert [r["referencia"] for r in registros] == ["BOE-A-2"]


def test_dudosos_no_incluye_lo_que_ya_tiene_el_pag(monkeypatch):
    items = [{"boe_id": "BOE-A-1", "titulo": "Resolución, por la que se aprueban las bases y se "
                                             "convoca la provisión de plaza de Coordinador."}]
    monkeypatch.setattr(bc.boe, "fetch_sumario", lambda f, d: _Sumario())
    monkeypatch.setattr(bc.boe, "items", lambda s: items)
    dudosos: list[dict[str, Any]] = []
    bc.sincronizar(None, date(2026, 12, 1), date(2026, 12, 1), {"BOE-A-1"}, dudosos=dudosos)  # type: ignore[arg-type]
    assert dudosos == []
    bc.sincronizar(None, date(2026, 12, 1), date(2026, 12, 1), set(), dudosos=dudosos)  # type: ignore[arg-type]
    assert [d["boe_id"] for d in dudosos] == ["BOE-A-1"]


class _Sumario:
    parsed = {"sumario": True}
    body = b""


@pytest.mark.parametrize(
    ("titulo", "nueva"),
    [
        ("Resolución 253/2026, del Departamento de Educación, por la que se publican los "
         "procedimientos selectivos de ingreso y de acceso al Cuerpo de Profesores.", True),
        ("Resolución de la Dirección General, por la que se publica la convocatoria de concurso "
         "oposición para el ingreso a la función pública docente.", True),
        ("Resolución, por la que se publica la convocatoria del proceso excepcional de "
         "estabilización de empleo temporal.", True),
        ("Resolución, por la que se convoca concurso oposición libre.", True),
        ("Resolución del Ayuntamiento de Bonares (Huelva), que deja parcialmente sin efecto la "
         "de 6 de noviembre de 2026, referente a la convocatoria para proveer varias plazas.",
         False),
    ],
)
def test_formulas_de_convocatoria(titulo, nueva):
    assert bc.es_convocatoria_nueva({"titulo": titulo}) is nueva


@pytest.mark.parametrize(
    "titulo",
    [
        "Acuerdo del Tribunal calificador número uno del proceso selectivo de acceso.",
        "Resolución, por la que se anuncia la celebración del sorteo de las pruebas selectivas.",
        "Resolución, por la que se establecen las bases comunes de determinados procesos "
        "selectivos.",
        "Resolución, por la que se convoca vacante en los órganos judiciales.",
        "Orden, por la que se convoca concurso para la provisión de plaza de notario/a.",
        "Resolución, por la que se convoca concurso ordinario n.º 326, para proveer Registros.",
        "Resolución de la Universidad de Girona, por la que se convoca concurso para la "
        "provisión de plazas de cuerpos docentes universitarios.",
    ],
)
def test_no_son_descartes_dudosos(titulo):
    assert bc.descarte_dudoso({"titulo": titulo}) is False


# --- organismo y comunidad ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("titulo", "organismo"),
    [
        ("Resolución, del Ayuntamiento de Santa Cruz de Tenerife, Fiestas de Santa Cruz de "
         "Tenerife, EPEL, M.P., referente a la convocatoria para proveer varias plazas.",
         "Ayuntamiento de Santa Cruz de Tenerife"),
        ("Resolución, del Ayuntamiento de Castell d'Aro, Platja d'Aro i s'Agaró (Girona), "
         "referente a la convocatoria para proveer tres plazas.",
         "Ayuntamiento de Castell d'Aro, Platja d'Aro i s'Agaró"),
        ("Resolución, del Ayuntamiento de Haro (La Rioja), que deja parcialmente sin efecto la "
         "de 20 de abril, referente a la convocatoria.", "Ayuntamiento de Haro"),
        ("Resolución, de la Comarca Consell Comarcal de les Garrigues (Lleida), referente a la "
         "convocatoria para proveer una plaza.", "Consell Comarcal de les Garrigues"),
        ("Resolución, de la Comarca Comunidad de Teruel, referente a la convocatoria.",
         "Comarca Comunidad de Teruel"),
        ("Resolución, de la Entidad Municipal Descentralizada de Valldoreix (Barcelona), referente "
         "a la convocatoria para proveer una plaza.", "Entidad Municipal Descentralizada de Valldoreix"),
    ],
)
def test_organismo(titulo, organismo):
    assert bc._organismo(titulo, "ADMINISTRACIÓN LOCAL") == organismo


def test_comunidad_entre_parentesis_sin_provincia():
    r = _registro(PLAZA, titulo="Resolución, de la Agrupación Secretarial de los Ayuntamientos "
                                "de Benabarre y Tolva (Aragón), referente a la convocatoria "
                                "para proveer una plaza.")
    assert r["provincia"] == "" and r["comunidad"] == "ARAGÓN"


@pytest.mark.parametrize(
    ("texto", "total"),
    [
        # Universidad de Zaragoza: el anuncio da un tramo por turno; el total es la suma.
        ("Se ha publicado la convocatoria de quince plazas para el ingreso por el turno de "
         "acceso libre, trece plazas por el turno de promoción interna y sesenta y ocho plazas "
         "por el turno de promoción interna vertical en la Escala Administrativa.", 96),
        ("Ingreso: 10 plazas por el turno libre y 5 plazas por el turno de promoción "
         "interna.", 15),
        # Un solo tramo no basta: no se sabe si es el total.
        ("Se convocan quince plazas por el turno de acceso libre.", None),
    ],
)
def test_total_de_plazas_por_turno(texto, total):
    assert bc._total_plazas(texto) == total


BASES_AEAT = (
    "2.2 En concreto, se convocan procesos selectivos para cubrir 1.065 plazas de acceso libre, y "
    "500 por promoción interna, en el Cuerpo General Administrativo.\n\n2.3 Del total de las "
    "plazas convocadas por el sistema de acceso libre se reservarán 144 para ser cubiertas por "
    "personas con un grado de discapacidad igual o superior al 33 por 100."
)


def test_plazas_libres_y_de_promocion_interna_de_las_bases_se_suman():
    """Agentes de la Hacienda Pública (BOE-A-2026-26950): salían 1.065, solo las libres."""
    total = bc._total_plazas(BASES_AEAT)
    assert total == 1565
    assert bc.plazas_por_turno(BASES_AEAT, [], "", total) == {
        "libres": 921, "discapacidad_general": 144, "internas": 500,
    }


def test_con_reserva_militar_no_se_reparte():
    """Las libres incluyen las de tropa y marinería: decir que son de acceso general engaña."""
    texto = BASES_AEAT + " Se reservan plazas a militares de Tropa y Marinería."
    assert bc.plazas_por_turno(texto, [], "", 1565) == {}


def test_la_reserva_militar_que_la_tabla_da_como_acceso_general_se_descuenta():
    """Arsenales (BOE-A-2026-24731): salían 70 libres y 53 eran para militares."""
    cupo = (
        "Del total de plazas convocadas, se reservarán {} para los militares profesionales de tropa "
        "y marinería. De este cupo, se reservarán 8 plazas para los militares profesionales que…"
    )
    tabla = {"contexto": "Turno libre. Número de plazas convocadas",
             "cabecera": ["Acceso general", "Discapacidad", "Total"], "filas": [["70", "9", "79"]]}
    assert bc.plazas_por_turno(cupo.format(53), [tabla], "", 79) == {
        "libres": 17, "discapacidad_general": 9, "reserva_militar": 53,
    }
    assert bc.plazas_por_turno(cupo.format(71), [tabla], "", 79) == {}  # no cuadra: no se da
    bases = BASES_AEAT + " " + cupo.format(100)
    assert bc.plazas_por_turno(bases, [], "", 1565) == {
        "libres": 821, "discapacidad_general": 144, "internas": 500, "reserva_militar": 100,
    }


@pytest.mark.parametrize(("texto", "total", "esperado"), [
    # Salamanca (BOE-A-2026-25890)
    ("se distribuyen del siguiente modo:\n\na) Turno de acceso libre: 31 puestos.\n\nb) Turno de "
     "reserva para personas con discapacidad: 4 puestos.", 35,
     {"libres": 31, "discapacidad_general": 4}),
    # Cataluña (BOE-A-2026-26814): la reserva de la promoción interna va con las internas
    ("– Plazas del contingente general por el turno de libre acceso: 97 plazas.\n\n– Plazas del "
     "contingente de reserva para personas con discapacidad por el turno de libre acceso: 11 plazas."
     "\n\n– Plazas del contingente general por el turno de promoción interna: 22 plazas.\n\n– Plazas "
     "del contingente de reserva para personas con discapacidad por el turno de promoción interna: "
     "2 plazas.", 132, {"libres": 97, "discapacidad_general": 11, "internas": 24}),
    # Valladolid (BOE-A-2026-24977)
    ("a) Cuatro (4) plazas para el turno de acceso libre.\n\nb) Una (1) plaza para el turno de "
     "acceso para personas con discapacidad, considerándose como tales…", 5,
     {"libres": 4, "discapacidad_general": 1}),
    # Granada (BOE-A-2026-25528)
    ("Se convoca proceso selectivo de acceso libre para la cobertura de once plazas de personal "
     "funcionario.\n\n1.2 Del total de plazas convocadas, se reserva una plaza para su cobertura por "
     "personas con discapacidad por enfermedad mental.", 11,
     {"libres": 10, "discapacidad_general": 1}),
])
def test_reparto_por_turno_en_lista_o_con_reserva_aparte(texto, total, esperado):
    assert bc.plazas_por_turno(texto, [], "", total) == esperado
    assert bc.plazas_por_turno(texto, [], "", total + 1) == {}  # no cuadra: no se da


def test_tabla_de_personal_laboral_con_total_turno_libre():
    tabla = {
        "cabecera": ["Grupo profesional", "Especialidad", "Acceso general",
                     "Reserva de tropa y marinería", "Total turno libre"],
        "filas": [
            ["General", "Reserva discapacidad", "Cupo últimos 10 años", "Cupo general"],
            ["M1", "AUTOMOCION.", "2", "1", "2", "9", "14"],
            ["Total", "2", "1", "2", "9", "14"],
        ],
    }
    assert bc.plazas_de_tablas([tabla]) == 14
    assert bc.plazas_por_turno("", [tabla], "", 14) == {
        "libres": 2, "discapacidad_general": 1, "reserva_militar": 11,
    }
    tabla["filas"][-1][-1] = "15"  # si no cuadra, no se da
    assert bc.plazas_de_tablas([tabla]) is None


@pytest.mark.parametrize(
    ("texto", "total"),
    [
        ("Se convocan un total de 35 puestos de trabajo (GIVA) vacantes.", 35),
        ("tiene por objeto la selección de personal para cubrir un puesto vacante del grupo A", 1),
        ("la selección de personal para cubrir 1 puesto vacante del grupo A", 1),
    ],
)
def test_total_de_puestos(texto, total):
    assert bc._total_plazas(texto) == total


@pytest.mark.parametrize(
    ("parrafo", "nombre"),
    [
        ("Una plaza de Ingeniero/a de Caminos, Canales y Puertos, perteneciente a la escala de "
         "Administración Especial.", "Ingeniero/a de Caminos, Canales y Puertos"),
        ("Una plaza de Fontanero/a, Sepulturero/a y Servicios Múltiples de la plantilla de "
         "personal laboral fijo.", "Fontanero/a, Sepulturero/a y Servicios Múltiples"),
        ("Una plaza de Administrativo/a, por el sistema de oposición.", "Administrativo/a"),
        ("Una plaza de Administrativo/a, adscrita al área de Personal, perteneciente a la "
         "escala de Administración General.", "Administrativo/a"),
    ],
)
def test_nombre_de_la_plaza_con_comas(parrafo, nombre):
    assert bc._categorias(parrafo) == [(1, nombre)]


@pytest.mark.parametrize(
    ("titulo", "esperado"),
    [
        ("por la que se convocan procesos selectivos para ingreso en el Cuerpo General "
         "Administrativo de la Administración del Estado, especialidad de Agentes de la Hacienda "
         "Pública.",
         "Cuerpo General Administrativo, especialidad de Agentes de la Hacienda Pública"),
        ("pruebas selectivas de acceso a la Escala Técnica Superior de Ingeniería, "
         "Infraestructuras e Instalaciones.",
         "Escala Técnica Superior de Ingeniería, Infraestructuras e Instalaciones"),
        ("selección para acceder a la Escala de funcionarios con habilitación de carácter "
         "nacional, Subescala de Secretaría, categoría de Entrada.",
         "Escala de funcionarios con habilitación de carácter nacional, Subescala de Secretaría, "
         "categoría de Entrada"),
        ("proceso selectivo para ingreso en el Cuerpo de Astrónomos.", "Cuerpo de Astrónomos"),
        ("proceso selectivo para ingreso como personal laboral fijo en los grupos profesionales "
         "M1, E2 y E1, sujetos al IV Convenio.",
         "Personal laboral fijo en los grupos profesionales M1, E2 y E1"),
    ],
)
def test_titulo_con_especialidad_o_con_comas(titulo, esperado):
    assert bc._titulo({"titulo": titulo}, []) == esperado


LABORAL = "proceso selectivo para ingreso, por el sistema general de acceso libre, en plazas de personal laboral fijo."
ESCALA = "ingreso, por el sistema general de acceso libre, en la Escala de Técnicos Especialistas de Laboratorio y Talleres."


@pytest.mark.parametrize(
    ("titulo", "texto", "esperado"),
    [
        # BOE-A-2026-27243: un anexo por plaza, con las siglas del organismo al final.
        (LABORAL,
         "Tres plazas.\n\nANEXO I\n\nRequisitos específicos de la plaza de Asesor/a Jurídico/a del CZFV\n\n"
         "IV. Requisitos específicos\n\nANEXO II\n\n"
         "Requisitos específicos de la plaza de Técnico/a de Gestión del CZFV\n\nPrograma",
         "Asesor/a Jurídico/a; Técnico/a de Gestión"),
        # BOE-A-2026-23650.
        ("acceso libre, de plazas de personal laboral de la Escala A.",
         "la provisión de dos plazas de Personal Técnico, de Gestión y de Administración y Servicios Laboral "
         "de la Escala A, Grupo Profesional Titulado/a Universitario. Técnico/a de Proyecto EUNICE, en el "
         "Vicerrectorado de Transformación Universitaria.", "Técnico/a de Proyecto EUNICE"),
        # El anuncio no lo dice: se queda como estaba.
        (LABORAL, "Tres plazas de personal laboral fijo, según las bases.", "Personal laboral fijo"),
        # BOE-A-2026-27265 y 27264: solo se distinguían por la especialidad.
        (ESCALA, "en la de Escala de Técnicos Especialistas de Laboratorio y Talleres, especialidad "
         "Electricidad de la Universidad de Zaragoza, mediante el sistema de concurso-oposición.",
         "Escala de Técnicos Especialistas de Laboratorio y Talleres, especialidad Electricidad"),
        (ESCALA, "Escala de Técnicos Especialistas de Laboratorio y Talleres, Especialidad Resto de "
         "especialidades (Servicio de Líquidos Criogénicos) de la Universidad de Zaragoza, mediante",
         "Escala de Técnicos Especialistas de Laboratorio y Talleres, especialidad Resto de especialidades "
         "(Servicio de Líquidos Criogénicos)"),
        # Con varias especialidades no se elige una.
        (ESCALA, "Escala de Técnicos Especialistas de Laboratorio y Talleres, especialidad Electricidad. "
         "Escala de Técnicos Especialistas de Laboratorio y Talleres, especialidad Mecánica.",
         "Escala de Técnicos Especialistas de Laboratorio y Talleres"),
    ],
)
def test_puesto_que_solo_dice_el_texto(titulo, texto, esperado):
    assert bc._titulo({"titulo": titulo}, [], texto) == esperado


def test_plaza_solo_para_discapacidad_intelectual():
    titulo = "en la Escala Básica de Apoyo, para personas con discapacidad intelectual."
    assert bc.plazas_por_turno("", [], titulo, 1) == {"discapacidad_intelectual": 1}


def test_provincia_del_boletin_y_del_nombre_con_articulo():
    titulo = ("Resolución de 1 de diciembre de 2026, de la Gerencia Municipal de Urbanismo del "
              "Ayuntamiento de Los Realejos, referente a la convocatoria para proveer una plaza.")
    texto = f"En el «Boletín Oficial de la Provincia de Santa Cruz de Tenerife» número 1.\n\n{PLAZA}"
    assert _registro(texto, titulo=titulo)["provincia"] == "SANTA CRUZ DE TENERIFE"
    dos = texto + " «Boletín Oficial de la Provincia de Las Palmas»"
    assert _registro(dos, titulo=titulo)["provincia"] == ""
    ulpgc = "Universidad de Las Palmas de Gran Canaria"
    assert bc._provincia_de_organismo(ulpgc) == "LAS PALMAS"


def test_turno_libre_y_promocion_interna_en_la_misma_frase():
    texto = ("Bases para la cobertura por el sistema de concurso-oposición, turno libre, de seis (6) "
             "plazas y por promoción interna, de cuatro (4) plazas, vacantes en la Escala de Gestión.")
    total = bc._total_plazas(texto)
    assert total == 10
    assert bc.plazas_por_turno(texto, [], "", total) == {"libres": 6, "internas": 4}


def test_comunidad_de_una_universidad_que_no_la_nombra():
    from oposiciones import geografia

    assert geografia.comunidad_de_universidad("Universidad de La Laguna") == "CANARIAS"
    assert geografia.comunidad_de_universidad("Universitat Jaume I") == "COMUNITAT VALENCIANA"
    assert geografia.comunidad_de_universidad("Universidad de Castilla-La Mancha") == "CASTILLA-LA MANCHA"
    assert geografia.comunidad_de_universidad("Universidad Internacional Menéndez Pelayo") is None
    assert geografia.comunidad_de_universidad("Ayuntamiento de Vigo") is None


# --- quién convoca ----------------------------------------------------------------------------


@pytest.mark.parametrize(("firma", "organismo", "comunidad", "provincia"), [
    # BOE-A-2026-27243 y 26268.
    ("Delegación Especial del Estado en el Consorcio de la Zona Franca de Vigo",
     "Consorcio de la Zona Franca de Vigo", "GALICIA", "PONTEVEDRA"),
    ("Delegación Especial del Estado en el Consorcio Zona Franca de Cádiz",
     "Consorcio Zona Franca de Cádiz", "ANDALUCÍA", "CÁDIZ"),
    # Sin saber dónde está, no se inventa.
    ("Delegación Especial del Estado en el Consorcio de la Zona Franca de Aguaclara",
     "Consorcio de la Zona Franca de Aguaclara", "", ""),
    # Son el propio ministerio.
    ("Subsecretaría", "Ministerio de Hacienda", "", ""),
    ("Secretaría de Estado de Función Pública", "Ministerio de Hacienda", "", ""),
])
def test_consorcio_que_el_boe_publica_bajo_un_ministerio(firma, organismo, comunidad, provincia):
    titulo = (f"Resolución de 21 de diciembre de 2026, de la {firma}, por la que se convoca proceso "
              "selectivo para ingreso, por el sistema general de acceso libre, en plazas de personal "
              "laboral fijo.")
    r = _registro("Tres plazas.", titulo=titulo, departamento="MINISTERIO DE HACIENDA")
    assert (r["organismo"], r["comunidad"], r["provincia"]) == (organismo, comunidad, provincia)
    assert r["ambito"] == "NACIONAL"
