"""Temario: formatos reales del BOE y de PDFs de boletines, reproducidos en miniatura."""

from __future__ import annotations

import logging
from pathlib import Path

from oposiciones.providers import pdf
from oposiciones.providers.temario import extraer_temario

FIXTURES = Path(__file__).parent / "fixtures"


def _boe(*parrafos: str) -> str:
    """Texto como lo devuelve el XML del BOE: un párrafo por bloque, separados por línea vacía."""
    return "\n\n".join(parrafos)


def _numerados(desde: int, hasta: int, prefijo: str = "") -> list[str]:
    return [f"{prefijo}{n}. Contenido del tema {n}." for n in range(desde, hasta + 1)]


BASES = [
    "1. Publicación",
    "1.1 La presente convocatoria se publicará en la sede electrónica.",
    "2. Descripción de las plazas",
    "3. Requisitos de las personas aspirantes",
    "Madrid, 17 de noviembre de 2026.–El Subsecretario.",
]


# --- programa único -------------------------------------------------------------------------


def test_programa_unico_con_bloques_que_reinician_numeracion():
    texto = _boe(
        *BASES,
        "ANEXO I",
        "Programa",
        "Materias comunes",
        *_numerados(1, 12),
        "Materias específicas",
        "A) Materias transversales",
        *_numerados(1, 30),
        "ANEXO II",
        "Instrucciones para presentar la solicitud",
        "1. Rellene el formulario.",
    )
    temario, avisos = extraer_temario(texto)
    assert temario["temas"] == 42
    assert [b["temas"] for b in temario["bloques"]] == [12, 30]
    assert temario["bloques"][1]["titulo"] == "A) Materias transversales"
    assert temario["a_elegir"] is False
    assert temario["confianza"] == 0.75
    assert temario["evidencia"].startswith("Materias comunes: 1. Contenido del tema 1")
    assert avisos == []


def test_las_bases_numeradas_antes_del_anexo_no_cuentan():
    texto = _boe(*BASES, *_numerados(4, 14), "ANEXO I", "Programa", *_numerados(1, 5))
    assert extraer_temario(texto)[0]["temas"] == 5


def test_tema_n_sin_encabezado_programa():
    texto = _boe("Bases de la convocatoria.", "Temario", *_numerados(1, 20, "Tema "))
    temario, _ = extraer_temario(texto)
    assert temario["temas"] == 20
    assert temario["confianza"] == 0.9

    sin_encabezado = _boe("Bases.", "Parte general", *_numerados(1, 6, "Tema "))
    assert extraer_temario(sin_encabezado)[0]["temas"] == 6


def test_numeracion_con_saltos_baja_confianza_y_avisa():
    texto = _boe("Programa", "Tema 1. Uno.", "Tema 2. Dos.", "Tema 4. Cuatro.")
    temario, avisos = extraer_temario(texto)
    assert temario["temas"] == 3
    assert temario["confianza"] == 0.75
    assert any("saltos" in aviso for aviso in avisos)


# --- áreas a elegir por el aspirante -----------------------------------------------------------


def test_areas_a_elegir_con_distinto_tamano_dan_rango():
    texto = _boe(
        "ANEXO I",
        "Programa",
        "Materias comunes",
        *_numerados(1, 12),
        "A) Materias transversales",
        *_numerados(1, 30),
        "B) Área temática: Material rodante",
        *_numerados(31, 65),
        "C) Área temática: Instalaciones fijas",
        *_numerados(31, 60),
    )
    temario, avisos = extraer_temario(texto)
    assert temario["temas"] is None
    assert temario["rango"] == [72, 77]
    assert temario["a_elegir"] is True
    assert [o["temas"] for o in temario["opciones"]] == [77, 72]
    assert "elija cada aspirante" in avisos[0]


def test_areas_a_elegir_del_mismo_tamano_dan_numero():
    texto = _boe(
        "Programa",
        "Materias comunes",
        *_numerados(1, 12),
        "B) Área temática: Material rodante",
        *_numerados(13, 47),
        "C) Área temática: Instalaciones fijas",
        *_numerados(13, 47),
    )
    temario, avisos = extraer_temario(texto)
    assert temario["temas"] == 47
    assert temario["a_elegir"] is True
    assert "rango" not in temario
    assert "con cualquiera son 47 temas" in avisos[0]


def test_una_sola_area_no_es_alternativa():
    texto = _boe(
        "Programa",
        "Materias comunes",
        *_numerados(1, 17),
        "A) Materias transversales",
        *_numerados(1, 34),
        "B) Área temática: Radioastronomía",
        *_numerados(35, 88),
    )
    temario, _ = extraer_temario(texto)
    assert temario["temas"] == 105
    assert temario["a_elegir"] is False


# --- varias plazas en un documento --------------------------------------------------------------


def _varias_plazas() -> str:
    return _boe(
        "ANEXO I",
        "Programa",
        "SUBGRUPO A1",
        "Temas comunes",
        *_numerados(1, 21, "Tema "),
        "Temas específicos",
        "Titulado/a Especialista en Ciencias de la Salud: Anatomía Patológica",
        *_numerados(22, 85, "Tema "),
        "Titulado/a Especialista en Ciencias de la Salud: Cardiología",
        *_numerados(22, 85, "Tema "),
        "Técnico/a Salud Pública",
        *_numerados(22, 80, "Tema "),
        "SUBGRUPO A2",
        "Temas comunes",
        *_numerados(1, 11, "Tema "),
        "Temas específicos",
        "Enfermero/a",
        *_numerados(12, 50, "Tema "),
        "Enfermero/a Especialista en Enfermería Obstétrico-Ginecológica (Matrona)",
        *_numerados(12, 50, "Tema "),
        "Dietista-Nutricionista",
        *_numerados(12, 45, "Tema "),
        "ANEXO II",
        "Órgano de selección",
    )


def test_varias_plazas_sin_referencia_da_opciones_y_rango():
    temario, avisos = extraer_temario(_varias_plazas())
    assert temario["temas"] is None
    assert temario["rango"] == [45, 85]
    assert len(temario["opciones"]) == 6
    assert temario["a_elegir"] is False
    assert "6 programas distintos" in avisos[0]


def test_varias_plazas_elige_por_titulo_y_grupo():
    casos = [
        ("ENFERMERO/A", "A2", "Enfermero/a", 50),
        ("ENFERMERA/O ESPECIALIDAD MATRONA", "A2", "Matrona", 50),
        ("DIETISTA Y NUTRICIONISTA", "A2", "Dietista", 45),
        ("Especialidad: CARDIOLOGIA", "A1", "Cardiología", 85),
        ("TÉCNICO/A DE SALUD PÚBLICA", "A1", "Salud Pública", 80),
    ]
    for titulo, grupo, programa, temas in casos:
        temario, avisos = extraer_temario(
            _varias_plazas(), {"titulo": titulo, "grupo_codigo": grupo}
        )
        assert programa in temario["programa"], titulo
        assert temario["temas"] == temas, titulo
        assert temario["bloques"][0]["titulo"] == "Temas comunes"
        assert temario["confianza"] == 0.8
        assert avisos == []


def test_varias_plazas_titulo_ambiguo_no_elige_y_usa_su_subgrupo():
    # A1 tiene programas de 85, 85 y 80 temas; los del A2 (45-50) no cuentan.
    temario, avisos = extraer_temario(
        _varias_plazas(), {"titulo": "Personal sanitario", "grupo_codigo": "A1"}
    )
    assert temario["temas"] is None
    assert temario["programa"] is None
    assert temario["rango"] == [80, 85]
    assert "agrupa 3 programas posibles (entre 80 y 85 temas)" in avisos[0]
    assert "por su referencia" not in avisos[0]


def test_ficha_con_varias_especialidades_del_mismo_tamano_da_numero():
    # Una ficha del PAG que agrupa muchas especialidades A1, todas de 85 temas.
    texto = _boe(
        "Programa",
        "SUBGRUPO A1",
        "Temas comunes",
        *_numerados(1, 21, "Tema "),
        "Titulado/a Especialista: Cardiología",
        *_numerados(22, 85, "Tema "),
        "Titulado/a Especialista: Neurología",
        *_numerados(22, 85, "Tema "),
        "SUBGRUPO A2",
        "Temas comunes",
        *_numerados(1, 11, "Tema "),
        "Enfermero/a",
        *_numerados(12, 50, "Tema "),
        "Logopeda",
        *_numerados(12, 50, "Tema "),
    )
    record = {"titulo": "Especialidad: CARDIOLOGIA. 4 NEUROLOGIA. 2", "grupo_codigo": "A1"}
    temario, avisos = extraer_temario(texto, record)
    assert temario["temas"] == 85
    assert "rango" not in temario
    assert "agrupa 2 programas distintos, todos de 85 temas" in avisos[0]


def test_varias_plazas_del_mismo_tamano_dan_numero():
    texto = _boe(
        "Programa",
        "Temas comunes",
        *_numerados(1, 10, "Tema "),
        "Fisioterapeuta",
        *_numerados(11, 40, "Tema "),
        "Logopeda",
        *_numerados(11, 40, "Tema "),
    )
    temario, avisos = extraer_temario(texto)
    assert temario["temas"] == 40
    assert "todos de 40 temas" in avisos[0]


# --- PDF (líneas) ----------------------------------------------------------------------------


def test_pdf_lineas_partidas_no_rompen_bloques():
    texto = "\n".join(
        [
            "BASES DE LA CONVOCATORIA",
            "Sexta. El ejercicio constará de 50 preguntas.",
            "ANEXO II",
            "TEMARIO",
            "Parte general",
            "Tema 1. La Constitución Española de 1978. Estructura y",
            "contenido. Derechos fundamentales.",
            "Tema 2. El Estatuto de Autonomía.",
            "Tema 3. La Ley 39/2015, de 1 de octubre, del Procedimiento",
            "15 de octubre: fases del procedimiento.",
            "Parte específica",
            "Tema 4. Ordenanzas municipales de tráfico.",
            "Tema 5. Seguridad vial.",
            "ANEXO III",
            "Modelo de solicitud",
        ]
    )
    temario, _ = extraer_temario(texto)
    assert temario["temas"] == 5
    assert [(b["titulo"], b["temas"]) for b in temario["bloques"]] == [
        ("Parte general", 3),
        ("Parte específica", 2),
    ]


def test_pdf_numeracion_sin_tema_ignora_numeros_fuera_de_secuencia():
    texto = "\n".join(
        [
            "ANEXO I. PROGRAMA",
            "1. La Constitución.",
            "2. La Corona.",
            "3. Las Cortes Generales, según el artículo",
            "66. de la Constitución.",
            "4. El Gobierno.",
        ]
    )
    temario, _ = extraer_temario(texto)
    assert temario["temas"] == 4
    assert temario["bloques"][0]["hasta"] == 4


# --- sin temario -----------------------------------------------------------------------------


def test_sin_temario():
    assert extraer_temario("Bases. Se valorarán los méritos.") == (None, [])
    pocos = _boe("Programa", "1. Uno.", "2. Dos.")
    assert extraer_temario(pocos) == (None, [])


def test_anuncio_que_remite_a_otro_boletin():
    texto = _boe(
        "En el «Boletín Oficial de la Provincia de Alicante» número 95, de 22 de mayo de "
        "2026, se han publicado las bases que han de regir la convocatoria para proveer:",
        "Una plaza de Letrado/a, por el sistema de oposición, en turno libre.",
        "El plazo será de veinte días hábiles desde la publicación en el «Boletín Oficial "
        "del Estado».",
    )
    temario, avisos = extraer_temario(texto)
    assert temario is None
    assert avisos == [
        "el texto solo anuncia la convocatoria: las bases, y el temario si lo hay, están "
        "en el «Boletín Oficial de la Provincia de Alicante»"
    ]


# --- integración con analizar --------------------------------------------------------------


def test_analyze_text_incluye_temario_y_avisos():
    result = pdf.analyze_text(_varias_plazas(), {"titulo": "Enfermero/a", "grupo_codigo": "A2"})
    assert result["extraido"]["temario"]["temas"] == 50
    sin_ref = pdf.analyze_text(_varias_plazas())
    assert sin_ref["extraido"]["temario"]["rango"] == [45, 85]
    assert any("programas distintos" in aviso for aviso in sin_ref["warnings"])


def test_analyze_fixture_boe_sin_temario():
    result = pdf.analyze_pdf(FIXTURES / "oposicion.pdf")
    assert result["extraido"]["temario"] is None


def test_pdf_conserva_lineas_y_silencia_pypdf():
    logging.getLogger("pypdf").setLevel(logging.WARNING)
    text = pdf.extract_text(FIXTURES / "oposicion.pdf")
    assert "\n" in text
    assert all(line == line.strip() and line for line in text.split("\n"))
    assert logging.getLogger("pypdf").level == logging.ERROR


def test_ficha_con_dos_especialidades_no_elige_programa():
    texto = _boe(
        "Programa",
        "Temas comunes",
        *_numerados(1, 21, "Tema "),
        "Titulado/a Sanitario: Médico/a de Admisión y Documentación Clínica",
        *_numerados(22, 85, "Tema "),
        "Titulado/a Sanitario/a: Odontología",
        *_numerados(22, 85, "Tema "),
        "Titulado/a Sanitario/a: Psicología Clínica",
        *_numerados(22, 80, "Tema "),
    )
    record = {"titulo": "Especialidades: Médico de admisión y documentación clínica. 3 "
                        "Odontología. 1", "grupo_codigo": "A1"}
    temario, _ = extraer_temario(texto, record)
    assert temario["programa"] is None
    assert temario["rango"] == [80, 85]

    una = {"titulo": "Odontología", "grupo_codigo": "A1"}
    elegido, _ = extraer_temario(texto, una)
    assert "Odontología" in elegido["programa"]
    assert elegido["temas"] == 85


def test_especialidades_paralelas_que_reinician_no_se_suman():
    # Caso real (Ministerio de Defensa, 218207): cinco especialidades, cada una del 1 al 34.
    texto = _boe(
        "Programa",
        "Temas específicos",
        "Enfermero/a especialista en Enfermería Familiar y Comunitaria",
        *_numerados(1, 34),
        "Enfermero/a especialista en Enfermería Pediátrica",
        *_numerados(1, 34),
        "Fisioterapeuta",
        *_numerados(1, 34),
        "Terapeuta Ocupacional",
        *_numerados(1, 34),
    )
    temario, avisos = extraer_temario(texto)
    assert temario["temas"] == 34
    assert len(temario["opciones"]) == 4
    elegido, _ = extraer_temario(texto, {"titulo": "TERAPEUTA OCUPACIONAL"})
    assert elegido["programa"] == "Terapeuta Ocupacional"


def test_partes_con_rangos_distintos_se_suman():
    # Caso real (Seguridad Social, 218520): programas de ejercicios distintos se suman.
    texto = _boe(
        "Programa de temas del primer ejercicio",
        "Derecho Civil",
        *_numerados(1, 35),
        "Programa de temas del tercer ejercicio",
        "Derecho Presupuestario",
        *_numerados(1, 34),
    )
    assert extraer_temario(texto)[0]["temas"] == 69


def test_partes_que_se_repiten_son_otra_categoria():
    # Caso real (buques, 220294): "Temario general" otra vez = otra categoría, con su turno.
    texto = _boe(
        "Temario",
        "TURNO LIBRE",
        "Primer Oficial de Máquinas",
        "Temario general: Organización de la Administración",
        *_numerados(1, 19, "Tema "),
        "Temario específico",
        *_numerados(1, 36, "Tema "),
        "Médico",
        "Temario general: Organización de la Administración",
        *_numerados(1, 18, "Tema "),
        "Temario específico",
        *_numerados(1, 36, "Tema "),
        "PROMOCIÓN INTERNA",
        "Primer Oficial de Máquinas",
        "Temario específico",
        *_numerados(1, 30, "Tema "),
    )
    libre = {"titulo": "PRIMER OFICIAL DE MÁQUINAS",
             "plazas": {"convocadas": 3, "libres": 3, "internas": 0}}
    interna = {"titulo": "PRIMER OFICIAL DE MÁQUINAS",
               "plazas": {"convocadas": 2, "libres": 0, "internas": 2}}
    assert extraer_temario(texto, libre)[0]["temas"] == 55
    assert extraer_temario(texto, interna)[0]["temas"] == 30
    medico, _ = extraer_temario(texto, {"titulo": "MÉDICO"})
    assert (medico["programa"], medico["temas"]) == ("Médico", 54)


def test_temario_de_meritos_se_aparta():
    # Caso real (Justicia, País Vasco): temario opcional de Derecho Civil Vasco + programa.
    texto = _boe(
        "El cuestionario versará sobre el temario siguiente:",
        "Temario para examen",
        *_numerados(1, 6, "Tema "),
        "ANEXO II",
        "Programa",
        *_numerados(1, 35, "Tema "),
    )
    temario, avisos = extraer_temario(texto)
    assert temario["temas"] == 35
    assert "«Temario para examen» (6 temas)" in avisos[0]


def test_errata_tama():
    texto = _boe("Programa", "Tema 1. Uno.", "Tema 2. Dos.", "Tama 3. Tres.", "Tema 4. Cuatro.")
    temario, avisos = extraer_temario(texto)
    assert temario["temas"] == 4 and avisos == []


def _temas(n: int) -> list[str]:
    return [f"Tema {i}. Materia número {i}." for i in range(1, n + 1)]


def test_los_subanexos_son_materias_del_mismo_programa():
    """Inspectores de Hacienda (BOE-A-2026-26951): solo se contaba el primer subanexo, y dos
    materias con los mismos temas no son alternativas."""
    texto = "\n\n".join([
        "ANEXO I", "Programa para el ingreso en el Cuerpo Superior", "ANEXO I.1.1", "Derecho Civil",
        *_temas(16), "Derecho Mercantil", *_temas(14), "ANEXO I. 3.1", "Sistema Financiero",
        *_temas(16), "ANEXO II", "Instrucciones", *_temas(5),
    ])
    temario, _ = extraer_temario(texto)
    assert temario is not None and temario["temas"] == 46


def test_cada_especialidad_suma_la_parte_comun_y_la_suya():
    """Instituciones Penitenciarias y Vigilancia Aduanera: se sumaban todas las especialidades."""
    texto = "\n\n".join([
        "ANEXO I", "Programa", "Parte común", *_temas(9), "Especialidad Juristas, apartado A)",
        "Derecho Penal", *_temas(5), "Derecho Procesal", *_temas(3),
        "Especialidades de Psicólogos y Navegación", "Derecho Marítimo", *_temas(4),
        "Especialidad Psicólogos/Psicólogas, apartado A)", *_temas(6),
        "Especialidad de Navegación", *_temas(7),
    ])
    temario, avisos = extraer_temario(texto)
    assert temario is not None and temario["temas"] is None and temario["a_elegir"]
    assert temario["opciones"] == [
        {"programa": "Especialidad Juristas", "temas": 17},
        {"programa": "Especialidad Psicólogos/Psicólogas", "temas": 19},
        {"programa": "Especialidad de Navegación", "temas": 20},
    ]
    assert any("entre 17 y 20 temas" in a for a in avisos)
