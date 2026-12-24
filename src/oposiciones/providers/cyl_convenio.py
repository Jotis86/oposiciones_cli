"""Titulación de cada categoría de personal laboral de la Junta de Castilla y León.

El listado de datos abiertos no la dice, pero la fija el convenio colectivo del personal laboral de la
Administración General (Resolución de 19 de junio de 2023, anexos I, II y IV), leído el 24/12/2026.
Los textos resumen el título y el carnet que pide cada categoría.

- Las bases pueden concretar algo más (art. 50): la web dice de dónde sale y remite a ellas.
- Solo se usa si el grupo de la convocatoria es el del convenio: una reclasificación deja el dato vacío.
- No están las que el convenio no nombra o reparte en especialidades (encargados, informática de apoyo…).
"""

from __future__ import annotations

import re

from ..normalize import norm

ORIGEN = "convenio"

_ESO = "Título de Graduado en Educación Secundaria Obligatoria o FP de Grado Básico, o equivalente"
_BACHILLER = "Título de Bachiller o de FP de Grado Medio, o equivalente"
_B = "Permiso de conducir B"
_CE = "Permiso de conducir C+E"
_CIENCIAS = "u otro del ámbito de las ciencias del comportamiento o la psicología"

# Categoría -> grupo del convenio, titulación, nivel equivalente (A2, B, C1, C2) y otro requisito.
# Sin nivel cuando pide un título concreto de grado medio: con el bachillerato no basta.
_CATEGORIAS: dict[str, tuple[str, str, str | None, str]] = {
    "tecnico del menor": (
        "II", f"Título de Grado en Educación Social, Psicología o Pedagogía, {_CIENCIAS}", "A2", ""),
    "educador de centros": (
        "II", "Título de Grado en Educación Primaria, Educación Social, Pedagogía o Psicología, o Maestro",
        "A2", ""),
    "educador de personas con discapacidad": (
        "II", "Título de Grado en Educación Primaria con mención en Pedagogía Terapéutica, Educación "
        f"Social, Pedagogía o Psicología, {_CIENCIAS}", "A2", ""),
    "responsable de centro de educacion infantil": (
        "II", "Título de Grado que habilite como maestro de Educación Infantil, o Maestro de esa "
        "especialidad", "A2", ""),
    "enfermero": ("II", "Título de Grado en Enfermería, o equivalente", "A2", ""),
    "fisioterapeuta": ("II", "Título de Grado en Fisioterapia, o equivalente", "A2", ""),
    "logopeda": ("II", "Título de Grado en Logopedia, o equivalente", "A2", ""),
    "terapeuta ocupacional": ("II", "Título de Grado en Terapia Ocupacional, o equivalente", "A2", ""),
    "encargado de servicios generales": (
        "III", "Título de Técnico Superior de la familia de Hostelería y Turismo", "B", ""),
    "tecnico superior en educacion infantil": (
        "III", "Título de Técnico Superior en Educación Infantil", "B", ""),
    "tecnico de apoyo al menor": ("III", "Título de Técnico Superior en Integración Social", "B", ""),
    "ayudante tecnico educativo": (
        "III", "Título de Técnico Superior en Integración Social, Educación Infantil o Mediación "
        "Comunicativa", "B", ""),
    "tecnico auxiliar": ("III", "Título de Técnico Superior en Proyectos de Obra Civil", "B", _B),
    "controlador pecuario": (
        "III", "Título de Técnico Superior en Ganadería y Asistencia en Sanidad Animal", "B", _B),
    "celador de medio ambiente": (
        "III", "Título de Técnico Superior en Gestión Forestal y del Medio Natural", "B",
        f"{_B} y licencia de armas D"),
    "capataz": (
        "III", "Título de Técnico Superior de la familia Agraria, o de Industrias Alimentarias en "
        "Vitivinicultura o en Procesos y Calidad", "B", _B),
    "tecnico de farmacia": ("III", "Título de Técnico en Farmacia y Parafarmacia", None, ""),
    "tecnico en cocina y gastronomia": ("III", "Título de Técnico en Cocina y Gastronomía", None, ""),
    "tecnico de atencion directa": (
        "III", "Título de Técnico en Atención a Personas en Situación de Dependencia o en Cuidados "
        "Auxiliares de Enfermería, o equivalente", None, ""),
    "tecnico de mantenimiento": (
        "III", "Título de FP de Grado Medio de las familias de Instalación y Mantenimiento, Energía y "
        "Agua, Electricidad y Electrónica, Edificación y Obra Civil, o Madera, Mueble y Corcho",
        None, _B),
    "tecnico en mecanica mantenimiento": (
        "III", "Título de FP de Grado Medio de la familia de Transporte y Mantenimiento de Vehículos",
        None, _B),
    "tractorista": ("III", "Título de FP de Grado Medio de la familia Agraria", None, _B),
    "oficial pecuario": (
        "III", "Título de FP de Grado Medio de la familia Agraria, en producción agropecuaria o "
        "agroecológica", None, _B),
    "conductor": ("III", _BACHILLER, "C1", f"{_CE} o D"),
    "conductor maquinista": ("III", _BACHILLER, "C1", _CE),
    "oficial de montes conductor maquinista de autobomba": ("III", _BACHILLER, "C1", _CE),
    "operador de centro de mando": ("III", _BACHILLER, "C1", ""),
    "auxiliar de biblioteca": ("III", _BACHILLER, "C1", ""),
    "almacenero": ("III", _BACHILLER, "C1", ""),
    "gobernante": ("III", _BACHILLER, "C1", ""),
    "peon": ("IV", _ESO, "C2", ""),
    "peon de montes y extincion": ("IV", _ESO, "C2", ""),
    "vigilante de incendios": ("IV", _ESO, "C2", ""),
    "personal de servicios": ("IV", _ESO, "C2", ""),
    "personal subalterno": ("IV", _ESO, "C2", ""),
    "auxiliar de carreteras": ("IV", _ESO, "C2", _B),
}
# Como lo escribe el listado -> como lo llama el convenio.
_OTROS_NOMBRES = {
    "educador de centros dependientes": "educador de centros",
    "educador persona con discapacidad": "educador de personas con discapacidad",
    "educador personas con discapacidad": "educador de personas con discapacidad",
    "educador de persona con discapacidad": "educador de personas con discapacidad",
}


def requisitos(titulo: str, grupo: str | None) -> tuple[str, str | None, str] | None:
    """Titulación, nivel y otro requisito de «Técnico-a de Farmacia» en el grupo «III»."""
    nombre = norm(re.sub(r"[-/]a\b", "", titulo)).replace("-", " ")
    nombre = " ".join(nombre.split())
    entrada = _CATEGORIAS.get(_OTROS_NOMBRES.get(nombre, nombre))
    if entrada is None or entrada[0] != (grupo or "").upper():
        return None
    return entrada[1:]
