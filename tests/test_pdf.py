from __future__ import annotations

from pathlib import Path

import pytest

from oposiciones.errors import UsageError
from oposiciones.providers import boe, pdf

FIXTURES = Path(__file__).parent / "fixtures"


def test_analyze_boe_text():
    document = boe.parse_document((FIXTURES / "boe_document.xml").read_bytes())
    result = pdf.analyze_text(document["texto"])
    extraido = result["extraido"]
    assert extraido["plazas"]["valor"] == 4
    assert extraido["plazo"]["dias"] == 20
    assert extraido["plazo"]["tipo"] == "hábiles"
    assert extraido["tasa"]["valor"] == 15.5
    assert extraido["titulacion"] is not None
    assert extraido["grupo"]["valor"] == "C2"
    assert extraido["requisitos"]
    assert extraido["pruebas"]


def test_analyze_record_fallback(sample_records):
    result = pdf.analyze_text("Texto sin datos estructurados.", sample_records[0])
    extraido = result["extraido"]
    assert extraido["plazas"]["valor"] == 4
    assert extraido["organismo"]["valor"] == "Ayuntamiento de Alicante/Alacant"
    assert extraido["grupo"]["valor"] == "C2"
    assert extraido["titulacion"]["valor"].startswith("Graduado")


def test_analyze_word_numbers():
    result = pdf.analyze_text("El plazo será de veinte días hábiles y un mes de antigüedad.")
    assert result["extraido"]["plazo"]["dias"] == 20


def test_analyze_short_text_warning():
    result = pdf.analyze_text("Muy corto.")
    assert any("muy corto" in warning for warning in result["warnings"])


def test_extract_and_analyze_pdf():
    result = pdf.analyze_pdf(FIXTURES / "oposicion.pdf")
    assert result["fuente"]["tipo"] == "pdf"
    assert result["extraido"]["plazas"]["valor"] == 4
    assert result["extraido"]["plazo"]["dias"] == 20
    assert result["extraido"]["tasa"]["valor"] == 15.5


def test_extract_text_missing_file(tmp_path: Path):
    with pytest.raises(UsageError):
        pdf.extract_text(tmp_path / "no-existe.pdf")


def test_extract_text_wrong_extension(tmp_path: Path):
    path = tmp_path / "documento.txt"
    path.write_text("hola", encoding="utf-8")
    with pytest.raises(UsageError):
        pdf.extract_text(path)


# --- grupo -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Se convoca una plaza de Técnico, subgrupo A1.", "A1"),
        ("Plaza encuadrada en el Grupo C, Subgrupo C2, de la escala.", "C2"),
        ("Grupo/Subgrupo A2 de clasificación profesional.", "A2"),
        ("Pertenece al grupo B de clasificación.", "B"),
        ("Grupo de clasificación profesional: C1.", "C1"),
    ],
)
def test_grupo_con_contexto(texto, esperado):
    grupo = pdf.analyze_text(texto)["extraido"]["grupo"]
    assert grupo["valor"] == esperado
    assert grupo["confianza"] == 0.85


@pytest.mark.parametrize(
    "texto",
    [
        "Anexo B) Programa de materias.",
        "Estar en posesión del permiso de conducir clase B.",
        "b) Tener cumplidos dieciséis años.",
    ],
)
def test_grupo_b_suelta_no_cuenta(texto):
    assert pdf.analyze_text(texto)["extraido"]["grupo"] is None


def test_grupo_contexto_gana_a_b_suelta_previa():
    texto = "Anexo B) Programa. Se convoca una plaza de Técnico, subgrupo A1."
    assert pdf.analyze_text(texto)["extraido"]["grupo"]["valor"] == "A1"


def test_grupo_suelto_de_dos_caracteres_con_confianza_baja():
    grupo = pdf.analyze_text("Plaza de Administrativo (C1).")["extraido"]["grupo"]
    assert grupo["valor"] == "C1"
    assert grupo["confianza"] == 0.6


def test_grupo_contexto_gana_a_la_ficha(sample_records):
    record = dict(sample_records[0], grupo_codigo="C2")
    grupo = pdf.analyze_text("Plaza del subgrupo C1.", record)["extraido"]["grupo"]
    assert grupo["valor"] == "C1"


def test_grupo_ficha_gana_a_codigo_suelto(sample_records):
    record = dict(sample_records[0], grupo_codigo="C2")
    grupo = pdf.analyze_text("Anexo C1: temario.", record)["extraido"]["grupo"]
    assert grupo["valor"] == "C2"
    assert grupo["evidencia"] == "Ficha del PAG"


# --- plazas ------------------------------------------------------------------------------


def test_plazas_reserva_previa_no_gana():
    texto = (
        "Del total, se reservan 2 plazas para personas con discapacidad. "
        "Se convocan 12 plazas de Auxiliar Administrativo."
    )
    plazas = pdf.analyze_text(texto)["extraido"]["plazas"]
    assert plazas["valor"] == 12
    assert "convocan" in plazas["evidencia"]


def test_plazas_misma_frase_convoca_y_reserva():
    texto = "Se convocan 10 plazas, de las cuales 1 plaza se reserva al cupo de discapacidad."
    assert pdf.analyze_text(texto)["extraido"]["plazas"]["valor"] == 10


def test_plazas_reserva_que_menciona_la_convocatoria():
    texto = (
        "Se reservan 3 plazas de esta convocatoria para promoción interna. "
        "Cuatro plazas de Agente de Policía Local."
    )
    assert pdf.analyze_text(texto)["extraido"]["plazas"]["valor"] == 4


def test_plazas_ficha_antes_que_reserva(sample_records):
    texto = "Se reservan 2 plazas para personas con discapacidad."
    plazas = pdf.analyze_text(texto, sample_records[0])["extraido"]["plazas"]
    assert plazas["valor"] == 4
    assert plazas["evidencia"] == "Ficha del PAG"


def test_plazas_solo_reserva_confianza_baja():
    texto = "Se reservan 2 plazas para personas con discapacidad."
    plazas = pdf.analyze_text(texto)["extraido"]["plazas"]
    assert plazas["valor"] == 2
    assert plazas["confianza"] == 0.4


def test_plazas_palabra_no_numerica_sigue_buscando():
    texto = "Las plazas convocadas son dos plazas de Conserje."
    assert pdf.analyze_text(texto)["extraido"]["plazas"]["valor"] == 2


# --- plazo en meses ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "meses"),
    [
        ("El plazo de presentación de solicitudes será de un mes.", 1),
        ("Las solicitudes se presentarán en el plazo de dos meses.", 2),
        ("Plazo: 1 mes desde la publicación en el BOE.", 1),
    ],
)
def test_plazo_en_meses_no_se_convierte_a_dias(texto, meses):
    plazo = pdf.analyze_text(texto)["extraido"]["plazo"]
    assert plazo["dias"] is None
    assert plazo["meses"] == meses
    assert plazo["tipo"] == "fecha a fecha"


def test_plazo_en_dias_incluye_meses_nulo():
    plazo = pdf.analyze_text("El plazo será de veinte días hábiles.")["extraido"]["plazo"]
    assert plazo["dias"] == 20
    assert plazo["meses"] is None


# --- titulación ------------------------------------------------------------------------------


def _titulacion(texto, record=None):
    return pdf.analyze_text(texto, record)["extraido"]["titulacion"]


def test_titulacion_no_elige_permiso_de_conducir_aunque_sea_mas_largo():
    texto = (
        "Estar en posesión del título de Bachiller o equivalente. "
        "Estar en posesión del permiso de conducir de la clase B, en vigor en la fecha de "
        "finalización del plazo de presentación de solicitudes y durante todo el proceso."
    )
    assert _titulacion(texto)["valor"].startswith("Estar en posesión del título de Bachiller")


def test_titulacion_solo_permiso_de_conducir_no_es_titulacion():
    texto = "Estar en posesión del permiso de conducir clase B."
    assert _titulacion(texto) is None


def test_titulacion_usa_ficha_si_el_texto_solo_tiene_permiso(sample_records):
    texto = "Estar en posesión del permiso de conducir clase B."
    titulacion = _titulacion(texto, sample_records[0])
    assert titulacion["evidencia"] == "Ficha del PAG"


def test_titulacion_ignora_nombre_de_la_plaza():
    texto = (
        "Se convoca una plaza de Técnico Superior de Administración General. "
        "Estar en posesión del título de Licenciado o Grado en Derecho."
    )
    assert "Licenciado" in _titulacion(texto)["valor"]


def test_titulacion_ignora_documentacion_a_aportar():
    texto = (
        "Estar en posesión del título de Graduado en Educación Secundaria Obligatoria. "
        "Junto a la solicitud deberá aportarse copia compulsada de la titulación exigida y del "
        "documento nacional de identidad, así como del justificante de pago de la tasa."
    )
    assert "Graduado en Educación Secundaria" in _titulacion(texto)["valor"]


def test_titulacion_empate_gana_la_primera():
    texto = (
        "Estar en posesión del título de Diplomado en Enfermería. "
        "Estar en posesión del título de Grado en Enfermería."
    )
    assert "Diplomado" in _titulacion(texto)["valor"]


def test_titulacion_sin_la_palabra_titulo():
    texto = "Requisitos de los aspirantes: estar en posesión del Bachiller o equivalente."
    assert "Bachiller" in _titulacion(texto)["valor"]


def test_titulacion_no_infiere_grupo_b_del_permiso():
    texto = "Estar en posesión del permiso de conducir clase B."
    assert pdf.analyze_text(texto)["extraido"]["grupo"] is None


# --- tasa ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "valor"),
    [
        ("La tasa por derechos de examen es de 15,30 euros.", 15.3),
        ("Derechos de examen: 22,50 €.", 22.5),
        ("La tasa asciende a 30 euros.", 30.0),
        ("La tasa será de 30 €.", 30.0),
        ("El importe de la tasa es de 1.234,56 euros.", 1234.56),
        ("El importe de la tasa es de 1.500 euros.", 1500.0),
        ("La tasa es de 12.50 euros.", 12.5),
    ],
)
def test_tasa_es_numero(texto, valor):
    tasa = pdf.analyze_text(texto)["extraido"]["tasa"]
    assert tasa["valor"] == valor
    assert isinstance(tasa["valor"], float)


def test_tasa_evidencia_es_la_frase_completa():
    texto = (
        "Se reservan 2 plazas para personas con discapacidad. Requisitos: estar en posesión "
        "del permiso de conducir clase B. La tasa por derechos de examen es de 15,30 euros. "
        "El pago se hará por transferencia."
    )
    tasa = pdf.analyze_text(texto)["extraido"]["tasa"]
    assert tasa["evidencia"] == "La tasa por derechos de examen es de 15,30 euros."


def test_tasa_evidencia_abarca_frases_si_el_importe_esta_en_otra():
    texto = "Primero. Derechos de examen: el importe será de 9,75 euros. Segundo."
    tasa = pdf.analyze_text(texto)["extraido"]["tasa"]
    assert tasa["valor"] == 9.75
    assert tasa["evidencia"] == "Derechos de examen: el importe será de 9,75 euros."


def test_tasa_no_empieza_a_mitad_de_numero():
    # Antes "1.234,56" podía leerse como 234.56.
    tasa = pdf.analyze_text("Tasa: 1.234,56 euros.")["extraido"]["tasa"]
    assert tasa["valor"] == 1234.56


def test_tasa_sin_importe():
    assert pdf.analyze_text("Estarán exentos de la tasa los desempleados.")["extraido"][
        "tasa"
    ] is None


def test_tasa_respaldo_por_frase():
    # Más de 140 caracteres entre "tasa" y el importe: no casa el patrón principal, pero la
    # frase menciona la tasa y un importe.
    relleno = "conforme a la ordenanza fiscal reguladora vigente " * 4
    texto = f"La tasa, {relleno}, asciende a 18,00 euros."
    tasa = pdf.analyze_text(texto)["extraido"]["tasa"]
    assert tasa["valor"] == 18.0
    assert tasa["confianza"] == 0.6
