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
from . import grupos
from .boletines import extraer_bases
from .temario import extraer_temario, tokens_titulo

_SENTENCE_SPLIT = re.compile(r"(?<=[.;:])\s+|\n+")
# "20 plazas", "1.700 plazas" (miles con punto).
# También "una (1) plaza": el número entre paréntesis tras la palabra.
_PLAZAS = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d{1,4})\)?\s+plazas?\b", re.IGNORECASE)
# Hasta cuatro palabras antes de "plazas": "sesenta y cuatro plazas", "ciento veinte plazas".
_PLAZAS_WORD = re.compile(
    r"\b((?:[a-záéíóúüñ]+\s+){0,3}[a-záéíóúüñ]+)\s+plazas?\b", re.IGNORECASE
)
# "El número de plazas convocadas … será de 1.700".
_PLAZAS_SERA = re.compile(
    r"n[uú]mero (?:total )?de plazas[^.;]{0,160}?\bser[aá] de (\d{1,3}(?:\.\d{3})+|\d{1,4})\b",
    re.IGNORECASE,
)
# Frases con "plaza" que no convocan nada ("no ser titular de una plaza", "plaza en propiedad").
_PLAZAS_NO_CONVOCA = re.compile(
    r"titular de|en propiedad|plaza de origen|ocupar|ocupe|desempe[nñ]|tel[eé]fono|"
    r"no ser |no haber|haber sido",
    re.IGNORECASE,
)
# "cubrir N plazas", "proveer N plazas": la frase que da el número de la convocatoria.
_PLAZAS_CUBRIR = re.compile(r"cubrir|proveer|provisi[oó]n", re.IGNORECASE)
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
# "veinte días hábiles", "20 días naturales", "veinte (20) días naturales".
_DIAS = re.compile(
    r"\b(\d{1,3}|[a-záéíóúüñ]+)(?:\s*\(\d{1,3}\))?\s+d[ií]as?\s+(h[aá]biles|naturales)\b",
    re.IGNORECASE,
)
_PLAZO_SOLICITUD = re.compile(
    r"solicitud|instancia|presentaci[oó]n|inscripci[oó]n|participar", re.IGNORECASE
)
# Plazos que no son el de solicitudes.
_OTRO_PLAZO = re.compile(
    r"reclamaci|subsana|alegaci|renuncia|impugna|recurso|revisi[oó]n|aplazamiento|"
    # "El plazo máximo para resolver el proceso selectivo no podrá exceder de seis meses, a contar
    # desde la finalización del plazo de presentación de solicitudes".
    r"incorpora|desaparici|omitid|excluid|\bresolver\b",
    re.IGNORECASE,
)
_NO_ES_PLAZO = re.compile(
    r"demandante|desemple|anterior a|antig[uü]edad|experiencia|servicios prestados|"
    r"al menos|como m[ií]nimo",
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
_GRUPO_PISTA = re.compile(r"plaza|cuerpo|escala|categor|funcionari|clasifica|personal|puesto")
_NIVEL_IDIOMA = re.compile(
    r"\bnivel|idioma|lengua|ingles|frances|aleman|\bcert|mcer|marco comun|toefl|toeic|ielts|"
    r"aptis|cambridge|linguaskill|\bb[12]\b"
)
_GRUPO_ORIGEN = re.compile(
    r"pertenecer|pertenezcan|procedan|de origen|antig[uü]edad|desde (el|los|un) (sub)?grupo|"
    r"cuerpos? o escalas? (del|de los) (sub)?grupos?|"
    # "De los cuerpos o escalas de la Administración General del Estado del subgrupo A2",
    # "De los cuerpos o escalas postales y telegráficos, adscritos al subgrupo A2".
    r"cuerpos o escalas (de la|de las|postales)\b.{0,120}\b(sub)?grupos?\b|"
    # «Del Cuerpo de Delineantes,
    # adscrito al grupo B», «los funcionarios de los cuerpos docentes clasificados en el subgrupo A2».
    r"promoci[oó]n interna: (personal )?funcionari|^\W*(\w\) )?del cuerpo de\b|"
    r"\blos funcionarios (del|de los cuerpos)\b|desde cuerpos (docentes )?de(l)? (sub)?grupo|"
    # Méritos: «se valorarán los servicios prestados en cuerpos y escalas del subgrupo A2».
    r"servicios (efectivos )?prestados|cuerpos y escalas del (grupo|subgrupo)|"
    r"se valorar[aá]n?\b|"
    # Tribunal: «un funcionario o funcionaria del grupo A1, con licenciatura».
    r"\bun[ao]? funcionari[oa]\b( o funcionaria)? del (sub)?grupo",
    re.IGNORECASE,
)
# «Doña … Escala Superior de Técnicos. Grupo A, subgrupo A1.»: el grupo de un miembro del tribunal.
_SOLO_GRUPO = re.compile(r"^\W*(?:sub)?grupo\b[^.]{0,30}\.?$", re.IGNORECASE)
_PRESENTA_PROMOCION = re.compile(r"promoci[oó]n interna\s*:$", re.IGNORECASE)
_PERSONA = re.compile(r"\bDo(?:n|ña) [A-ZÁÉÍÓÚÑ]")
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
# Títulos que puntúan en el concurso, no los que se exigen: "Por cada título…, sin contar el
# requerido", "– Por estar en posesión del título de Máster…".
_TIT_MERITO = re.compile(
    r"\bpor cada\b|\bsin contar\b|\bpuntos?\b|\bse valorara|^\W*por (?:estar|hallarse) en posesion"
)
# Rótulo de la frase anterior: "Titulación:" / "Bachiller o Técnico."
_TIT_ROTULO = re.compile(r"\btitulacion(?:es)?(?: \w+){0,3}\W*$")
_TIT_MINIMO = 3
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
    "veintiuna": 21,
    "veintiuno": 21,
    "veintidos": 22,
    "veintitres": 23,
    "veinticuatro": 24,
    "veinticinco": 25,
    "veintiseis": 26,
    "veintisiete": 27,
    "veintiocho": 28,
    "veintinueve": 29,
    "treinta": 30,
    "cuarenta": 40,
    "cincuenta": 50,
    "sesenta": 60,
    "noventa": 90,
    "ciento": 100,
}


_DECENAS = {"treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70,
            "ochenta": 80, "noventa": 90}
_CENTENAS = {"cien": 100, "ciento": 100, "doscientos": 200, "doscientas": 200,
             "trescientos": 300, "trescientas": 300, "cuatrocientos": 400, "cuatrocientas": 400,
             "quinientos": 500, "quinientas": 500, "seiscientos": 600, "seiscientas": 600,
             "setecientos": 700, "setecientas": 700, "ochocientos": 800, "ochocientas": 800,
             "novecientos": 900, "novecientas": 900}


def _palabras_a_numero(words: list[str]) -> int | None:
    """"sesenta y cuatro" -> 64, "ciento veinte" -> 120, "dos mil" -> 2000. None si no es un
    número completo."""
    total, actual = 0, 0
    previa: str | None = None
    for word in words:
        if word == "y":
            if previa not in _DECENAS:
                return None
        elif word == "mil":
            total += (actual or 1) * 1000
            actual = 0
        elif word in _CENTENAS:
            actual += _CENTENAS[word]
        elif word in _DECENAS:
            actual += _DECENAS[word]
        elif word in _NUMBER_WORDS:
            actual += _NUMBER_WORDS[word]
        else:
            return None
        previa = word
    if previa in (None, "y"):
        return None
    return total + actual


def _parse_number(value: str) -> int | None:
    text = norm(value)
    if text.replace(" ", "").isdigit():
        return int(text.replace(" ", ""))
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", clean_text(value)):
        return int(clean_text(value).replace(".", ""))
    words = text.split()
    # El número más largo que termina justo antes de "plazas": "para cubrir sesenta y
    # cuatro" -> 64 (no 4).
    for start in range(len(words)):
        value_int = _palabras_a_numero(words[start:])
        if value_int is not None:
            return value_int
    return None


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
    match = _PLAZAS_SERA.search(sentence) or _PLAZAS.search(sentence)
    if match:
        return int(match.group(1).replace(".", "")), 0.9
    for word in _PLAZAS_WORD.finditer(sentence):
        value = _parse_number(word.group(1))
        if value is not None:
            return value, 0.8
    return None


def _menciona(sentence: str, record: dict[str, Any] | None) -> bool:
    """La frase nombra la plaza de la ficha (para documentos con varias categorías)."""
    buscadas = tokens_titulo((record or {}).get("titulo"))
    if not buscadas:
        return False
    return len(buscadas & tokens_titulo(sentence)) / len(buscadas) >= 0.6


def _extract_plazas(
    sentences: list[str], record: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """Plazas convocadas.

    Con la ficha del PAG (``analizar --referencia``) el número es el de la ficha: un mismo
    anuncio del BOE suele convocar varias categorías ("Tres plazas de TAG… Cinco plazas de
    Conserje…") y el texto no dice cuál es la de esta referencia. El texto se usa como
    evidencia si da el mismo número.

    Sin ficha, el orden es: frase que cubre/provee plazas, frase con verbo de convocatoria,
    frase neutra, "convocar N" y, solo si no hay nada más, una frase de reserva.
    """
    cubrir: list[tuple[int, float, str]] = []
    convoca: list[tuple[int, float, str]] = []
    neutra: list[tuple[int, float, str]] = []
    reserva: list[tuple[int, float, str]] = []
    for sentence in sentences:
        if _PLAZAS_NO_CONVOCA.search(sentence):
            continue
        found = _plazas_in(sentence)
        if found is None:
            continue
        value, confidence = found
        if _PLAZAS_RESERVA.search(sentence) and not _PLAZAS_CONVOCA.search(sentence):
            reserva.append((value, 0.4, sentence))
        elif _PLAZAS_CUBRIR.search(sentence):
            cubrir.append((value, confidence, sentence))
        elif _PLAZAS_CONVOCA.search(sentence):
            convoca.append((value, confidence, sentence))
        else:
            neutra.append((value, confidence, sentence))

    ficha = (record or {}).get("plazas") or {}
    if ficha.get("convocadas") is not None:
        convocadas = int(ficha["convocadas"])
        candidatas = [*cubrir, *convoca, *neutra]
        iguales = [c for c in candidatas if c[0] == convocadas]
        propias = [c for c in iguales if _menciona(c[2], record)]
        if propias or iguales:
            return _field(convocadas, 0.95, (propias or iguales)[0][2])
        return _field(convocadas, 0.9, "Ficha del PAG")

    for group in (cubrir, convoca, neutra):
        if group:
            value, confidence, sentence = group[0]
            return _field(value, confidence, sentence)
    for sentence in sentences:
        match = _CONVOCAR.search(sentence)
        if match:
            return _field(int(match.group(1)), 0.6, sentence)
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


def _extract_plazo(
    sentences: list[str], text: str, record: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """Plazo de presentación.

    Los plazos en meses no se convierten a días: según el art. 30.4 de la Ley 39/2015 se
    computan de fecha a fecha, así que se devuelve ``meses`` y ``dias`` queda a ``None``.
    """
    # Primero las frases sobre la presentación de solicitudes (mirando también la frase
    # anterior: "Plazo de presentación:" / "Quince días hábiles contados…"). Los plazos de
    # reclamaciones, renuncias o recursos no cuentan.
    de_solicitudes = [
        sentence for i, sentence in enumerate(sentences)
        if _PLAZO_SOLICITUD.search(f"{sentences[i - 1] if i else ''} {sentence}")
    ]
    con_plazo = [
        sentence for i, sentence in enumerate(sentences)
        if re.search(r"\bplazo\b", f"{sentences[i - 1] if i else ''} {sentence}", re.IGNORECASE)
    ]
    for grupo in (de_solicitudes, con_plazo):
        for sentence in grupo:
            if _OTRO_PLAZO.search(sentence):
                continue
            match = _DIAS.search(sentence)
            if match:
                days = _parse_number(match.group(1))
                if days is not None:
                    confianza = 0.8 if grupo is de_solicitudes else 0.6
                    return _plazo(days, match.group(2).casefold(), confianza, sentence)
            month = _MES.search(sentence)
            if month and not _NO_ES_PLAZO.search(sentence):
                months = _parse_number(month.group(1))
                if months is not None:
                    return _plazo(None, "fecha a fecha", 0.7, sentence, meses=months)
    # La ficha del PAG describe el plazo ("Veinte días hábiles contados a partir…").
    for plazo in (record or {}).get("plazos") or []:
        info = plazo.get("mas_informacion") or ""
        match = _DIAS.search(info)
        if match and (days := _parse_number(match.group(1))) is not None:
            return _plazo(days, match.group(2).casefold(), 0.75, f"Ficha del PAG: {info}")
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
    for index, sentence in enumerate(sentences):
        if not _TITULACION.search(sentence):
            continue
        plana = norm(sentence)
        # Nombrar "Formación Profesional" no basta: puede ser una firma, un cuerpo o una consejería.
        if _TIT_MERITO.search(plana) or not (
            _TIT_GRADO.search(plana) or _TIT_POSESION.search(plana)
        ):
            continue
        score = _titulacion_score(plana)
        if score == 2 and index and sentences[index - 1].endswith(":") and _TIT_ROTULO.search(
            norm(sentences[index - 1])
        ):
            score = _TIT_MINIMO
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
    """Grupo con contexto > ficha del PAG > código suelto > inferido por titulación.

    Se ignoran las frases sobre el grupo de origen de la promoción interna ("pertenecer como
    funcionario a un cuerpo del subgrupo C1"). Con ficha, primero las frases que nombran la
    plaza; si el texto da otro grupo, manda la ficha (el anuncio puede ser de varias
    categorías), salvo un B explícito, que el PAG no distingue de C1.
    """
    con_contexto: list[tuple[str, str]] = []
    for index, sentence in enumerate(sentences):
        # "Grupo de clasificación: C1." queda partido en dos frases por los dos puntos.
        if sentence.endswith(":") and index + 1 < len(sentences):
            sentence = f"{sentence} {sentences[index + 1]}"
        if _GRUPO_ORIGEN.search(sentence):
            continue
        # «Promoción interna: Personal funcionario del subgrupo C2» se lee junto y también partido en dos.
        if index and _PRESENTA_PROMOCION.search(sentences[index - 1]):
            continue
        if _SOLO_GRUPO.match(sentence) and _PERSONA.search(
            " ".join(sentences[max(0, index - 4) : index])
        ):
            continue
        match = _GRUPO_CTX.search(sentence)
        if match:
            con_contexto.append((match.group(1), sentence))
    ficha = (record or {}).get("grupo_codigo")
    propias = [c for c in con_contexto if _menciona(c[1], record)]
    if propias:
        return _field(propias[0][0], 0.9, propias[0][1])
    if con_contexto:
        valor, frase = con_contexto[0]
        if not ficha or valor == ficha or (valor == "B" and ficha == "C1"):
            return _field(valor, 0.85, frase)
    if ficha:
        return _field(ficha, 0.8, "Ficha del PAG")
    for index, sentence in enumerate(sentences):
        # Un código suelto no vale si la frase (o la anterior: "Nivel Avanzado C1: C1.") habla
        # del grupo de origen o de idiomas (niveles del marco europeo de lenguas, no grupos).
        contexto = f"{sentences[index - 1] if index else ''} {sentence}"
        if _GRUPO_ORIGEN.search(contexto) or _NIVEL_IDIOMA.search(norm(contexto)):
            continue
        # Y la frase tiene que hablar de la plaza: en listas ("● Advanced: C1.") un código
        # suelto casi nunca es un grupo.
        if not _GRUPO_PISTA.search(norm(sentence)):
            continue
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


def _extract_tasa(
    sentences: list[str], text: str, por_grupo: list[dict[str, Any]] | None = None,
    varios_grupos: bool = False,
) -> dict[str, Any] | None:
    """Tasa de examen como número (euros), con la frase completa como evidencia.

    Con ``por_grupo`` (plazas de varios grupos) no hay un importe único: ``valor`` es ``None``.
    Si son varios grupos y no se sabe la de cada uno, no se da la primera como si fuera la de todos."""
    if por_grupo:
        return {**_field(None, 0.8), "por_grupo": por_grupo}
    if varios_grupos:
        return None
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

    estatal = (record or {}).get("ambito") == "NACIONAL"
    extraido: dict[str, Any] = {
        "organismo": _extract_organismo(sentences, record),
        "plazas": _extract_plazas(sentences, record),
        "plazo": _extract_plazo(sentences, cleaned, record),
        "grupo": grupo,
        "titulacion": titulacion,
        "tasa": _extract_tasa(
            sentences, cleaned,
            grupos.tasas_por_grupo(text) if estatal else None,
            varios_grupos=estatal and len(((record or {}).get("raw") or {}).get("grupos") or []) > 1,
        ),
        "requisitos": _extract_list(sentences, _REQUISITO, 8),
        "pruebas": _extract_list(sentences, _PRUEBA, 6),
        "observaciones": _extract_list(sentences, _OBSERVACION, 3),
    }
    # El temario usa el texto sin aplanar: necesita los párrafos o las líneas.
    extraido["temario"], avisos_temario = extraer_temario(text, record)
    extraido["bases"] = extraer_bases(text)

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
