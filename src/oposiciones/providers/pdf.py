"""Extracción determinista de requisitos desde el texto de una convocatoria.

No usa LLM: aplica patrones sobre el texto y devuelve, para cada campo, el valor, una
confianza orientativa y la frase que lo justifica. Si el PDF es del BOE, el comando
``analizar`` prefiere el XML oficial, que es más limpio.
"""

from __future__ import annotations

import io
import logging
import re
from pathlib import Path
from typing import Any

from .. import config
from ..errors import UsageError
from ..normalize import clean_text, group_from_titulacion, norm
from .temario import extraer_temario

_SENTENCE_SPLIT = re.compile(r"(?<=[.;:])\s+|\n+")
_PLAZAS = re.compile(r"\b(\d{1,4})\s+plazas?\b", re.IGNORECASE)
_PLAZAS_WORD = re.compile(r"\b([a-záéíóúüñ]+)\s+plazas?\b", re.IGNORECASE)
# Frases que anuncian las plazas convocadas frente a las que hablan de reservas o cupos.
_PLAZAS_CONVOCA = re.compile(
    r"(\bconvoca(?:n|r|rse|das?|dos?)?\b|proveer|provisi[oó]n|cubrir|objeto de (?:la|esta|estas))",
    re.IGNORECASE,
)
_PLAZAS_RESERVA = re.compile(
    r"(reserv|cupo|discapacidad|promoci[oó]n interna|acumular)",
    re.IGNORECASE,
)
_CONVOCAR = re.compile(r"convocar(?:se)?\s+(?:para\s+proveer\s+)?(\d{1,4})", re.IGNORECASE)
_DIAS = re.compile(
    r"\b(\d{1,3}|[a-záéíóúüñ]+)\s+d[ií]as?\s+(h[aá]biles|naturales)\b",
    re.IGNORECASE,
)
_MES = re.compile(r"\b(un|dos|tres|cuatro|seis|\d{1,2})\s+mes(?:es)?\b", re.IGNORECASE)
_HASTA = re.compile(
    r"hasta\s+el\s+(\d{1,2}\s+de\s+[a-záéíóúüñ]+\s+de\s+\d{4})", re.IGNORECASE
)
# Grupo con contexto ("grupo C2", "subgrupo A1", "Grupo/Subgrupo A2"). El código va en
# mayúsculas para no confundir "b)" de una enumeración.
_GRUPO_CTX = re.compile(
    r"(?i:\b(?:sub)?grupo(?:\s*/\s*subgrupo)?(?:\s+profesional)?"
    r"(?:\s+de\s+clasificaci[oó]n(?:\s+profesional)?)?)\s*:?\s*[«\"“]?(A1|A2|B|C1|C2)\b"
)
# Sin contexto solo se aceptan códigos de dos caracteres: una "B" suelta es casi siempre un
# anexo, un apartado o el permiso de conducir.
_GRUPO_SUELTO = re.compile(r"\b(A1|A2|C1|C2)\b")
# Importe en formato español: "15,50", "1.234,56", "1.500", "30". La negación de detrás
# evita empezar a mitad de un número.
_IMPORTE = r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
_TASA = re.compile(
    r"(?:tasa|derechos?\s+de\s+examen)[^.]{0,140}?" + _IMPORTE + r"\s*(?:€|euros?\b)",
    re.IGNORECASE,
)
_EUROS = re.compile(_IMPORTE + r"\s*(?:€|euros?\b)", re.IGNORECASE)
_MILES = re.compile(r"\d{1,3}(?:\.\d{3})+")
_ORGANISMO = re.compile(
    r"((?:Ayuntamiento|Diputaci[oó]n|Consejer[ií]a|Ministerio|Universidad|Servicio|"
    r"Agencia|Gobierno|Consorcio|Fundaci[oó]n|Instituto|Entidad)\s+[^.;\n]{3,90})",
    re.IGNORECASE,
)
_TITULACION = re.compile(
    r"(estar en posesi[oó]n|titulaci[oó]n|graduado|licenciado|diplomado|bachiller|"
    r"t[eé]cnico superior|educaci[oó]n secundaria|formaci[oó]n profesional)",
    re.IGNORECASE,
)
# Señales para puntuar frases de titulación. Se aplican sobre ``norm(frase)``: minúsculas
# y sin tildes.
_TIT_TITULO = re.compile(r"\b(titulo|titulacion|titulaciones)\b")
_TIT_POSESION = re.compile(r"estar en posesion|hallarse en posesion")
_TIT_GRADO = re.compile(
    r"\b(graduad[oa]|grado en|grado universitario|licenciad[oa]|licenciatura|diplomad[oa]|"
    r"diplomatura|bachiller|bachillerato|doctor|doctorado|ingenier[oa]|arquitect[oa]|"
    r"educacion secundaria|eso\b|formacion profesional|tecnico superior|tecnico en|"
    r"certificado de escolaridad|master)"
)
_TIT_NEGATIVO = re.compile(
    r"\b(permiso de conducir|permiso de circulacion|carne|carnet|licencia de conduccion|"
    r"delitos? de naturaleza sexual|antecedentes penales|nacionalidad|capacidad funcional|"
    r"derechos de examen|tasa)\b"
)
_TIT_PLAZA = re.compile(r"\b(plazas? de|se convoca|convocatoria para|puesto de|categoria de)\b")
_TIT_DOCUMENTO = re.compile(r"\b(copia|fotocopia|compulsad[oa]|adjuntar|aportar|acompanar)\b")
_TIT_MINIMO = 2
_REQUISITO = re.compile(
    r"(nacionalidad|mayor de edad|edad|titulaci[oó]n|habilitaci[oó]n|experiencia|"
    r"capacidad funcional|no haber sido separado|estar en posesi[oó]n)",
    re.IGNORECASE,
)
_PRUEBA = re.compile(
    r"(fase de oposici[oó]n|concurso[ -]oposici[oó]n|ejercicio|entrevista|temario|prueba)",
    re.IGNORECASE,
)
_OBSERVACION = re.compile(r"(observaciones|nota informativa|advertencia)", re.IGNORECASE)
_NUMBER_WORDS = {
    "un": 1,
    "una": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "once": 11,
    "doce": 12,
    "trece": 13,
    "catorce": 14,
    "quince": 15,
    "dieciseis": 16,
    "diecisiete": 17,
    "dieciocho": 18,
    "diecinueve": 19,
    "veinte": 20,
    "veintiun": 21,
    "veintiuno": 21,
    "veintidos": 22,
    "veintitres": 23,
    "treinta": 30,
    "cuarenta": 40,
    "cincuenta": 50,
    "sesenta": 60,
    "noventa": 90,
    "ciento": 100,
}


def _parse_number(value: str) -> int | None:
    text = clean_text(value).casefold()
    if text.isdigit():
        return int(text)
    return _NUMBER_WORDS.get(text)


def _require_pypdf() -> Any:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise UsageError(
            "para analizar PDFs instala el extra: " + config.PDF_INSTALL
        ) from exc
    return PdfReader


def extract_text_from_bytes(data: bytes) -> str:
    """Texto del PDF, una línea por línea del documento (el temario necesita las líneas)."""
    reader_class = _require_pypdf()
    # pypdf avisa por logging de fuentes que no sabe decodificar del todo; no afecta al texto
    # que se usa aquí y llenaría stderr.
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        reader = reader_class(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:  # noqa: BLE001 - pypdf lanza errores variados
        raise UsageError(f"no se pudo leer el PDF: {type(exc).__name__}") from exc
    lines = [clean_text(line) for page in pages for line in page.splitlines()]
    return "\n".join(line for line in lines if line)


def extract_text(path: Path) -> str:
    target = path.expanduser()
    if not target.is_file():
        raise UsageError(f"no existe el PDF: {target}")
    if target.suffix.casefold() != ".pdf":
        raise UsageError("el fichero debe tener extensión .pdf")
    return extract_text_from_bytes(target.read_bytes())


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT.split(text) if part.strip()]


def _first_match(sentences: list[str], pattern: re.Pattern[str]) -> tuple[str, str] | None:
    for sentence in sentences:
        if pattern.search(sentence):
            return sentence, sentence
    return None


def _field(value: Any, confidence: float, evidence: str | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {"valor": value, "confianza": round(confidence, 2)}
    if evidence:
        data["evidencia"] = clean_text(evidence)[:300]
    return data


def _plazas_in(sentence: str) -> tuple[int, float] | None:
    match = _PLAZAS.search(sentence)
    if match:
        return int(match.group(1)), 0.9
    for word in _PLAZAS_WORD.finditer(sentence):
        value = _parse_number(word.group(1))
        if value is not None:
            return value, 0.8
    return None


def _extract_plazas(
    sentences: list[str], record: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """Prioriza la frase que convoca las plazas sobre las que hablan de reservas o cupos.

    Orden: frase con verbo de convocatoria, frase neutra, "convocar N", ficha del PAG y, solo
    si no hay nada más, una frase de reserva (con confianza baja).
    """
    convoca: list[tuple[int, float, str]] = []
    neutra: list[tuple[int, float, str]] = []
    reserva: list[tuple[int, float, str]] = []
    for sentence in sentences:
        found = _plazas_in(sentence)
        if found is None:
            continue
        value, confidence = found
        if _PLAZAS_CONVOCA.search(sentence):
            convoca.append((value, confidence, sentence))
        elif _PLAZAS_RESERVA.search(sentence):
            reserva.append((value, 0.4, sentence))
        else:
            neutra.append((value, confidence, sentence))
    for group in (convoca, neutra):
        if group:
            value, confidence, sentence = group[0]
            return _field(value, confidence, sentence)
    for sentence in sentences:
        match = _CONVOCAR.search(sentence)
        if match:
            return _field(int(match.group(1)), 0.6, sentence)
    if record:
        plazas = (record.get("plazas") or {}).get("convocadas")
        if plazas is not None:
            return _field(int(plazas), 0.6, "Ficha del PAG")
    if reserva:
        value, confidence, sentence = reserva[0]
        return _field(value, confidence, sentence)
    return None


def _plazo(
    dias: int | None,
    tipo: str | None,
    confianza: float,
    evidencia: str,
    *,
    meses: int | None = None,
    fin_texto: str | None = None,
) -> dict[str, Any]:
    return {
        "dias": dias,
        "meses": meses,
        "tipo": tipo,
        "fin_texto": fin_texto,
        "confianza": confianza,
        "evidencia": clean_text(evidencia)[:300],
    }


def _extract_plazo(sentences: list[str], text: str) -> dict[str, Any] | None:
    """Plazo de presentación.

    Los plazos en meses no se convierten a días: según el art. 30.4 de la Ley 39/2015 se
    computan de fecha a fecha, así que se devuelve ``meses`` y ``dias`` queda a ``None``.
    """
    for sentence in sentences:
        match = _DIAS.search(sentence)
        if match:
            days = _parse_number(match.group(1))
            if days is not None:
                return _plazo(days, match.group(2).casefold(), 0.8, sentence)
        month = _MES.search(sentence)
        if month:
            months = _parse_number(month.group(1))
            if months is not None:
                return _plazo(None, "fecha a fecha", 0.7, sentence, meses=months)
    match = _HASTA.search(text)
    if match:
        return _plazo(
            None, None, 0.7, match.group(0), fin_texto=clean_text(match.group(1))
        )
    return None


def _titulacion_score(sentence: str) -> int:
    """Puntúa si una frase describe la titulación exigida (texto ya normalizado con ``norm``).

    "Estar en posesión" por sí solo no basta: también se usa para el permiso de conducir o
    certificados. Una frase que nombra la plaza ("plaza de Técnico Superior") tampoco cuenta.
    """
    score = 0
    if _TIT_TITULO.search(sentence):
        score += 3
    if _TIT_POSESION.search(sentence):
        score += 1
    if _TIT_GRADO.search(sentence):
        score += 2
    if _TIT_NEGATIVO.search(sentence):
        score -= 5
    if _TIT_PLAZA.search(sentence):
        score -= 2
    if _TIT_DOCUMENTO.search(sentence):
        score -= 2
    return score


def _extract_titulacion(
    sentences: list[str], record: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """Elige la frase con más señales de titulación; a igualdad, la primera.

    Antes se elegía la frase más larga que mencionara "estar en posesión", lo que podía
    devolver el permiso de conducir o la documentación a presentar.
    """
    best: tuple[int, str] | None = None
    for sentence in sentences:
        if not _TITULACION.search(sentence):
            continue
        score = _titulacion_score(norm(sentence))
        if score >= _TIT_MINIMO and (best is None or score > best[0]):
            best = (score, sentence)
    if best is not None:
        return _field(clean_text(best[1])[:400], 0.7, best[1])
    if record and record.get("titulacion"):
        return _field(record["titulacion"], 0.8, "Ficha del PAG")
    return None


def _extract_grupo(
    sentences: list[str],
    titulacion: str | None,
    record: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Grupo con contexto > ficha del PAG > código suelto > inferido por titulación."""
    for index, sentence in enumerate(sentences):
        # "Grupo de clasificación: C1." queda partido en dos frases por los dos puntos.
        if sentence.endswith(":") and index + 1 < len(sentences):
            sentence = f"{sentence} {sentences[index + 1]}"
        match = _GRUPO_CTX.search(sentence)
        if match:
            return _field(match.group(1), 0.85, sentence)
    if record and record.get("grupo_codigo"):
        return _field(record["grupo_codigo"], 0.8, "Ficha del PAG")
    for sentence in sentences:
        match = _GRUPO_SUELTO.search(sentence)
        if match:
            return _field(match.group(1), 0.6, sentence)
    if titulacion:
        inferred = group_from_titulacion(titulacion)
        if inferred:
            return _field(inferred, 0.55, titulacion)
    return None


def _extract_organismo(sentences: list[str], record: dict[str, Any] | None) -> dict[str, Any] | None:
    if record and record.get("organismo"):
        return _field(record["organismo"], 0.95, "Ficha del PAG")
    for sentence in sentences[:40]:
        match = _ORGANISMO.search(sentence)
        if match:
            return _field(clean_text(match.group(1)), 0.7, sentence)
    return None


def _importe(raw: str) -> float:
    """Convierte un importe en formato español a número: "1.234,56" -> 1234.56."""
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    elif _MILES.fullmatch(raw):
        raw = raw.replace(".", "")
    return round(float(raw), 2)


def _sentence_around(text: str, start: int, end: int) -> str:
    """Frase (o frases) del texto que contienen el tramo ``start:end``."""
    left = 0
    for boundary in _SENTENCE_SPLIT.finditer(text, 0, start):
        left = boundary.end()
    right = _SENTENCE_SPLIT.search(text, end)
    return text[left : right.start() if right else len(text)].strip()


def _extract_tasa(sentences: list[str], text: str) -> dict[str, Any] | None:
    """Tasa de examen como número (euros), con la frase completa como evidencia."""
    match = _TASA.search(text)
    if match:
        return _field(
            _importe(match.group(1)),
            0.8,
            _sentence_around(text, match.start(), match.end()),
        )
    for sentence in sentences:
        if "tasa" in norm(sentence) or "derechos de examen" in norm(sentence):
            amount = _EUROS.search(sentence)
            if amount:
                return _field(_importe(amount.group(1)), 0.6, sentence)
    return None


def _extract_list(sentences: list[str], pattern: re.Pattern[str], limit: int) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for sentence in sentences:
        if not pattern.search(sentence):
            continue
        cleaned = clean_text(sentence)[:400]
        key = norm(cleaned)
        if key and key not in seen:
            seen.add(key)
            found.append(cleaned)
        if len(found) >= limit:
            break
    return found


def analyze_text(text: str, record: dict[str, Any] | None = None) -> dict[str, Any]:
    cleaned = clean_text(text)
    sentences = _sentences(cleaned)
    titulacion = _extract_titulacion(sentences, record)
    grupo = _extract_grupo(
        sentences, titulacion["valor"] if titulacion else None, record
    )

    extraido: dict[str, Any] = {
        "organismo": _extract_organismo(sentences, record),
        "plazas": _extract_plazas(sentences, record),
        "plazo": _extract_plazo(sentences, cleaned),
        "grupo": grupo,
        "titulacion": titulacion,
        "tasa": _extract_tasa(sentences, cleaned),
        "requisitos": _extract_list(sentences, _REQUISITO, 8),
        "pruebas": _extract_list(sentences, _PRUEBA, 6),
        "observaciones": _extract_list(sentences, _OBSERVACION, 3),
    }
    # El temario usa el texto sin aplanar: necesita los párrafos o las líneas.
    extraido["temario"], avisos_temario = extraer_temario(text, record)

    warnings: list[str] = []
    if not extraido["plazas"]:
        warnings.append("no se ha podido determinar el número de plazas")
    if not extraido["plazo"]:
        warnings.append("no se ha podido determinar el plazo de presentación")
    if not extraido["titulacion"]:
        warnings.append("no se ha podido determinar la titulación exigida")
    if len(cleaned) < 200:
        warnings.append("el texto extraído es muy corto; el PDF puede ser una imagen escaneada")
    warnings.extend(avisos_temario)

    return {
        "extraido": extraido,
        "warnings": warnings,
        "texto_chars": len(cleaned),
        "metodo": "determinista",
    }


def analyze_pdf(path: Path, record: dict[str, Any] | None = None) -> dict[str, Any]:
    text = extract_text(path)
    result = analyze_text(text, record)
    result["fuente"] = {"tipo": "pdf", "ruta": str(path.expanduser())}
    return result
