"""Extracción determinista del temario (programa) de unas bases.

Formatos que se reconocen, todos vistos en convocatorias reales:

- **Programa único** con bloques ("Materias comunes", "A) Materias transversales"...): la
  numeración puede reiniciarse en cada bloque. El temario es la suma de los bloques.
- **Áreas a elegir** por el aspirante ("B) Área temática: …", "C) Área temática: …"): no hay
  un número único; se da el rango.
- **Varias plazas en un documento** (temas comunes 1–21 y, por categoría, específicos 22–85):
  el temario de una plaza son sus comunes más su bloque. Con la referencia de la plaza se
  elige el bloque por el título; si no, se devuelven las opciones.

Las unidades de texto son los párrafos del XML del BOE o las líneas de un PDF. En los PDF
solo cuentan como encabezado las líneas con forma de encabezado ("ANEXO", "Temas comunes",
"A) …"), porque los temas largos se parten en varias líneas.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..normalize import clean_text, norm, strip_accents

# "Tema 5." y la errata real "Tama 5." (BOE-A-2026-10452, temario de Médico de buques).
_TEMA = re.compile(r"^\s*t[ea]ma\s+(\d{1,3})\b", re.IGNORECASE)
# "1. Texto", "1.- Texto", "1) Texto", "1º. Texto"; no "1.1 Texto" ni "1978. Texto".
_NUMERADO = re.compile(r"^\s*(\d{1,3})(?:\s*\.-|\s*[.\-–):]|º\.?)\s+(?=[^\d\s])")
# Encabezado de programa: "Programa", "ANEXO II. Temario", "Anexo II: Programa.",
# "Programa de temas para el segundo ejercicio…", "Programa de la especialidad X",
# "Temario para examen", "Temario por especialidades".
_INICIO_PROGRAMA = re.compile(
    r"^(anexo\s+[ivxlc\d]+(\s*\(?[a-z]\))?(\s*-\s*[a-z])?\s*[.:\-–]*\s*)?(programa|temario)"
    r"(\s*[.:]?\s*$|\s+(de|del|para|por|general|especifico|comun|comunes)\b)"
)
# Encabezados de PARTE de un programa: se suman ("del primer ejercicio", "general",
# "específico", "Parte común", "Bloque I", "Materias comunes", "A) …").
_PARTE = re.compile(
    r"\bejercicio\b|\bgeneral\b|especific|\bcomun(es)?\b|^parte\b|^bloque\b|^modulo\b|"
    r"^materias?\b|^temas?\b|^[a-h](\.\d)?\)\s|^[ivx]+\.\s"
)
# Encabezados que no nombran la categoría: códigos, turnos, anexos.
_SALTAR = re.compile(
    r"^(codigos?\b|turno\b|promocion interna|acceso libre|sistema general|anexo\b)"
)
# Un encabezado de programa que sí nombra la plaza: "Programa de la especialidad X".
_PROGRAMA_CON_NOMBRE = re.compile(r"\b(de la|del) (especialidad|categoria|cuerpo|escala|plaza)\b")
# Programas secundarios: temarios opcionales de méritos (p. ej. Derecho Civil Vasco).
_SECUNDARIO = re.compile(
    r"merito|voluntari|opten|optativ|cuestionario|derecho civil (vasco|foral)|foral"
)
_ANEXO = re.compile(r"^anexo\b")
_AMBITO = re.compile(r"^(sub)?grupo\s+[abc]\d?\b")
_ELIGE_ASPIRANTE = re.compile(r"\b(area tematica|itinerario|opcion|perfil)\b")
_ENCABEZADO_LINEA = re.compile(
    r"^(anexo\b|programa\b|temario\b|parte\b|bloque\b|modulo\b|materias?\b|"
    r"temas?\s+(comunes|especificos|generales)\b|(sub)?grupo\s+[abc]\d?\b|"
    r"[a-h]\)\s|[ivx]+\.?\s+[a-z]|area tematica\b)"
)
_REMITE = re.compile(r"se han? publicado[^.]{0,80}\bbases\b", re.IGNORECASE)
_BOLETIN = re.compile(r"«([^»]{5,90})»")
_MAX_ENCABEZADO = 160
_MIN_TEMAS = 3


@dataclass
class Bloque:
    titulo: str | None
    ambito: str | None
    contexto: list[str]
    numeros: list[int] = field(default_factory=list)
    primera: str = ""
    # Encabezados vistos desde el último tema (y, en el primer bloque de una zona, los que
    # preceden a su encabezado de programa): sirven para nombrar el programa.
    previos: list[str] = field(default_factory=list)
    # Está en un subanexo ("ANEXO I.3.1"): es una materia más del mismo programa.
    subanexo: bool = False

    @property
    def desde(self) -> int:
        return self.numeros[0]

    @property
    def hasta(self) -> int:
        return self.numeros[-1]

    @property
    def temas(self) -> int:
        return len(self.numeros)

    @property
    def huecos(self) -> bool:
        return self.numeros != list(range(self.desde, self.desde + len(self.numeros)))

    def resumen(self) -> dict[str, Any]:
        return {"titulo": self.titulo, "desde": self.desde, "hasta": self.hasta,
                "temas": self.temas}


@dataclass
class Opcion:
    programa: str | None
    bloques: list[Bloque]
    elige_aspirante: bool = False
    turno: str | None = None

    @property
    def temas(self) -> int:
        return sum(bloque.temas for bloque in self.bloques)


def _key(text: str) -> str:
    return strip_accents(clean_text(text).casefold())


def _unidades(text: str) -> tuple[list[str], bool]:
    """Párrafos (XML del BOE, separados por línea en blanco) o líneas (PDF)."""
    por_parrafos = "\n\n" in text
    partes = text.split("\n\n") if por_parrafos else text.split("\n")
    return [clean_text(parte) for parte in partes if clean_text(parte)], por_parrafos


def _es_encabezado(unidad: str, por_parrafos: bool) -> bool:
    if len(unidad) > _MAX_ENCABEZADO:
        return False
    if por_parrafos:
        return True
    return bool(_ENCABEZADO_LINEA.match(norm(unidad)))


def _es_inicio(unidad: str) -> bool:
    key = _key(unidad)
    return (
        len(unidad) <= 200
        and "doctorado" not in key
        and bool(_INICIO_PROGRAMA.match(key))
    )


def _numero_anexo(unidad: str) -> str | None:
    match = re.match(r"anexo\s+([ivxlc]+|\d+)\b", _key(unidad))
    return match.group(1) if match else None


def _es_subanexo(unidad: str, principal: str | None) -> bool:
    """"ANEXO I.3.1" dentro de "ANEXO I": sigue siendo el mismo programa."""
    return bool(principal) and bool(
        re.match(rf"anexo\s+{principal}\s*\.\s*\d", _key(unidad))
    )


def _regiones(unidades: list[str]) -> list[tuple[int, int, bool]]:
    """Zonas de programa: (inicio, fin, con "Tema N"). Cada encabezado de programa abre una
    zona que termina en el siguiente encabezado de programa o en el siguiente ANEXO."""
    fuertes = [i for i, u in enumerate(unidades) if _TEMA.match(u)]
    inicios = [i for i, u in enumerate(unidades) if _es_inicio(u)]
    regiones = []
    for n, inicio in enumerate(inicios):
        siguiente = inicios[n + 1] if n + 1 < len(inicios) else len(unidades)
        principal = next(
            (a for u in (unidades[inicio], *unidades[max(0, inicio - 1):inicio])
             if (a := _numero_anexo(u))), None,
        )
        fin = next(
            (i for i in range(inicio + 1, siguiente)
             if _ANEXO.match(_key(unidades[i])) and len(unidades[i]) <= _MAX_ENCABEZADO
             and not _es_subanexo(unidades[i], principal)),
            siguiente,
        )
        regiones.append((inicio, fin, any(inicio <= i < fin for i in fuertes)))
    return regiones


def _region_sin_encabezado(unidades: list[str]) -> tuple[int, int, bool] | None:
    """Sin encabezado "Programa": desde un poco antes del primer "Tema N" (para recoger los
    encabezados de bloque) hasta el siguiente ANEXO."""
    fuertes = [i for i, u in enumerate(unidades) if _TEMA.match(u)]
    if len(fuertes) < _MIN_TEMAS:
        return None
    inicio = max(0, fuertes[0] - 3)
    fin = next(
        (i for i in range(fuertes[0] + 1, len(unidades))
         if _ANEXO.match(_key(unidades[i])) and len(unidades[i]) <= _MAX_ENCABEZADO),
        len(unidades),
    )
    return inicio, fin, True


def _bloques(
    unidades: list[str], por_parrafos: bool, region: tuple[int, int, bool]
) -> tuple[list[Bloque], bool] | None:
    inicio, fin, con_tema = region
    patron = _TEMA if con_tema else _NUMERADO
    bloques: list[Bloque] = []
    actual: Bloque | None = None
    encabezados: list[str] = []
    ambito: str | None = None
    subanexo = False
    for unidad in unidades[inicio:fin]:
        match = patron.match(unidad)
        numero = int(match.group(1)) if match else None
        if numero is not None and actual is not None and not encabezados and not con_tema:
            # Sin "Tema N", un número que no sigue la secuencia suele ser una línea partida.
            if numero not in (actual.hasta + 1, 1):
                numero = None
        if numero is None:
            if _es_encabezado(unidad, por_parrafos):
                if _AMBITO.match(norm(unidad)):
                    ambito = unidad
                    encabezados = []
                elif not _ANEXO.match(_key(unidad)):
                    encabezados.append(unidad)
                elif re.match(r"anexo\s+([ivxlc]+|\d+)\s*\.\s*\d", _key(unidad)):
                    subanexo = True
            continue
        nuevo = (
            actual is None
            or bool(encabezados)
            or numero <= actual.hasta
            or actual.ambito != ambito
        )
        if nuevo:
            contexto = (actual.contexto if actual and not encabezados else []) + encabezados
            titulos = [h for h in encabezados if not _es_inicio(h) or _PARTE.search(norm(h))]
            actual = Bloque(
                titulo=titulos[-1] if titulos else (encabezados[-1] if encabezados else None),
                ambito=ambito,
                contexto=contexto,
                primera=unidad,
                previos=list(encabezados),
                subanexo=subanexo,
            )
            bloques.append(actual)
            encabezados = []
        assert actual is not None
        actual.numeros.append(numero)
    total = sum(bloque.temas for bloque in bloques)
    if total < (2 if con_tema else _MIN_TEMAS):
        return None
    # Lo que precede a la zona suele ser el nombre de la categoría ("Primer Oficial de
    # Máquinas", "Plaza de Técnico de Laboratorio. / CÓDIGO PL000804").
    anteriores: list[str] = []
    for unidad in reversed(unidades[max(0, inicio - 3):inicio]):
        if patron.match(unidad) or _TEMA.match(unidad) or len(unidad) > _MAX_ENCABEZADO:
            break
        anteriores.insert(0, unidad)
    bloques[0].previos = anteriores + bloques[0].previos
    return bloques, con_tema


@dataclass
class Programa:
    bloques: list[Bloque]
    etiqueta: str | None
    secundario: bool
    turno: str | None = None


_TURNO_INTERNA = re.compile(r"promocion interna")
_TURNO_LIBRE = re.compile(r"turno libre|acceso libre|ingreso libre|sistema general de acceso libre")


def _etiqueta(previos: list[str]) -> str | None:
    for encabezado in previos:
        clave = norm(encabezado)
        if _PARTE.search(clave) or _SALTAR.match(clave):
            continue
        if _es_inicio(encabezado) and not _PROGRAMA_CON_NOMBRE.search(clave):
            continue
        return encabezado.rstrip(":. ")
    return None


def _agrupar(bloques: list[Bloque]) -> list[Programa]:
    """Agrupa los bloques en programas.

    Empieza un programa nuevo un encabezado de programa que no es una parte ("Programa",
    "Temario para examen", "Programa de la especialidad X") o una parte que se repite en el
    mismo subgrupo ("Temario general" otra vez: es otra categoría). Las partes distintas
    ("del primer ejercicio", "del tercer ejercicio") se suman.
    """
    programas: list[Programa] = []
    actual: Programa | None = None
    vistos: set[tuple[str | None, str]] = set()
    turno: str | None = None
    for bloque in bloques:
        # "TURNO LIBRE" / "PROMOCIÓN INTERNA" agrupan los programas que siguen.
        for encabezado in bloque.previos:
            clave = norm(encabezado)
            if len(clave) <= 40 and _TURNO_INTERNA.search(clave):
                turno = "interna"
            elif len(clave) <= 40 and _TURNO_LIBRE.search(clave):
                turno = "libre"
        abre = any(_es_inicio(h) and not _PARTE.search(norm(h)) for h in bloque.previos)
        tipo = (bloque.ambito, norm(bloque.titulo or ""))
        repetido = bool(tipo[1]) and tipo in vistos
        if actual is None or abre or repetido:
            actual = Programa(
                [],
                _etiqueta(bloque.previos),
                bool(_SECUNDARIO.search(norm(" ".join(bloque.previos)))),
                turno,
            )
            programas.append(actual)
            vistos = set()
        actual.bloques.append(bloque)
        if tipo[1]:
            vistos.add(tipo)
    return programas


_ESPECIALIDAD = re.compile(r"^especialidad(es)?\s+(?:de\s+)?(.+?)(?:,?\s+apartado\s+[a-z]\)?)?[.:]?$")


def _clave_especialidad(nombre: str) -> str:
    """"Psicólogos/Psicólogas" y "Psicólogos y Psicólogas" son la misma especialidad."""
    raices = (re.sub(r"(?:o|a|os|as)$", "", p) for p in norm(nombre).split() if p != "y")
    return " ".join(dict.fromkeys(raices))


def _por_especialidad(bloques: list[Bloque]) -> list[Opcion]:
    """"Parte común", "Especialidad Juristas, apartado A)", "Especialidad Psicólogos, apartado A)":
    cada aspirante estudia la parte común y la de su especialidad, no la suma de todas. Una parte
    puede ser de varias: "Especialidades de Navegación, Propulsión y Comunicaciones"."""
    nombres: dict[str, str] = {}
    de_quien: list[tuple[Bloque, set[str]]] = []
    actuales: set[str] = set()
    for bloque in bloques:
        for encabezado in bloque.previos:
            match = _ESPECIALIDAD.match(_key(encabezado))
            if not match:
                continue
            partes = re.split(r",\s*|\s+y\s+", match.group(2)) if match.group(1) else [match.group(2)]
            actuales = {_clave_especialidad(parte) for parte in partes}
            if not match.group(1):
                nombres.setdefault(next(iter(actuales)), re.split(r",\s+apartado", encabezado)[0].rstrip(":. "))
        de_quien.append((bloque, set(actuales)))
    if len(nombres) < 2 or all(suyas for _, suyas in de_quien):
        return []
    return [
        Opcion(nombre, [b for b, suyas in de_quien if not suyas or clave in suyas],
               elige_aspirante=True)
        for clave, nombre in nombres.items()
    ]


def _opciones(bloques: list[Bloque]) -> list[Opcion]:
    """Agrupa los bloques en programas posibles (uno por plaza o por área a elegir)."""
    opciones: list[Opcion] = []
    ambitos: list[str | None] = []
    for bloque in bloques:
        if bloque.ambito not in ambitos:
            ambitos.append(bloque.ambito)
    for ambito in ambitos:
        propios = [b for b in bloques if b.ambito == ambito]
        inicios: dict[int, int] = {}
        for bloque in propios:
            inicios[bloque.desde] = inicios.get(bloque.desde, 0) + 1
        # Áreas que elige el aspirante: lo dice el encabezado ("B) Área temática: …"). Tiene
        # prioridad sobre la numeración, porque las áreas también pueden continuarla.
        por_eleccion = [
            b for b in propios
            if b.titulo and _ELIGE_ASPIRANTE.search(norm(b.titulo))
        ]
        por_numeracion = [b for b in propios if b.desde > 1 and inicios[b.desde] > 1]
        if len(por_numeracion) < 2 and not any(b.subanexo for b in propios):
            # Programas paralelos que reinician la numeración: varios bloques con nombre propio
            # (no "Parte común", "Bloque I"…) con exactamente el mismo rango, p. ej. cinco
            # especialidades de enfermería, cada una del tema 1 al 34. Las partes que se suman
            # tienen rangos distintos (1–35 y 1–34; 1–40, 1–48 y 1–52).
            rangos: dict[tuple[int, int], int] = {}
            con_nombre = [
                b for b in propios
                if b.desde == 1 and b.titulo and not _PARTE.search(norm(b.titulo))
            ]
            for bloque in con_nombre:
                rangos[(bloque.desde, bloque.hasta)] = rangos.get((bloque.desde, bloque.hasta), 0) + 1
            paralelos = [b for b in con_nombre if rangos[(b.desde, b.hasta)] > 1]
            if len(paralelos) > 1:
                por_numeracion = paralelos
        elige = len(por_eleccion) > 1
        if elige:
            alternativas = por_eleccion
        else:
            alternativas = por_numeracion if len(por_numeracion) > 1 else []
        fijos = [b for b in propios if b not in alternativas]
        if not alternativas:
            opciones.append(Opcion(ambito or (fijos[0].titulo if fijos else None), fijos))
            continue
        for alternativa in alternativas:
            titulo = alternativa.titulo or ambito
            opciones.append(Opcion(titulo, [*fijos, alternativa], elige_aspirante=elige))
    return opciones


_GENERICAS = {
    "especialidad", "especialidades", "plaza", "plazas", "categoria", "puesto", "cuerpo",
    "escala", "del", "de", "la", "las", "los", "y", "en", "el", "con", "para", "por",
}


def _tokens(text: str | None) -> set[str]:
    tokens = set()
    for token in norm(text).split():
        if len(token) < 3 or token in _GENERICAS or token.isdigit():
            continue
        # enfermero/enfermera, titulado/titulada: se compara sin la vocal final.
        tokens.add(token[:-1] if len(token) > 4 and token[-1] in "oa" else token)
    return tokens


def _del_grupo(opciones: list[Opcion], record: dict[str, Any] | None) -> list[Opcion]:
    """Opciones del subgrupo de la plaza ("SUBGRUPO A2"), si el documento los separa."""
    grupo = ((record or {}).get("grupo_codigo") or "").upper()
    if not grupo:
        return opciones
    mismo_grupo = [
        o for o in opciones
        if o.bloques and o.bloques[0].ambito
        and re.search(rf"\b{re.escape(grupo)}\b", o.bloques[0].ambito.upper())
    ]
    return mismo_grupo or opciones


def tokens_titulo(text: str | None) -> set[str]:
    """Palabras que distinguen un título de plaza (sin genéricas ni género)."""
    return _tokens(text)


def _nombre(opcion: Opcion) -> set[str]:
    """Palabras que identifican un programa: su nombre y el título de su último bloque."""
    return _tokens(f"{opcion.programa or ''} {opcion.bloques[-1].titulo or ''}")


def _turno_de(record: dict[str, Any] | None) -> str | None:
    """Turno de la ficha: por sus plazas o, si no, por la vía."""
    plazas = (record or {}).get("plazas") or {}
    libres, internas = plazas.get("libres") or 0, plazas.get("internas") or 0
    if internas and not libres:
        return "interna"
    if libres and not internas:
        return "libre"
    via = norm(f"{(record or {}).get('viagrupo') or ''} {(record or {}).get('via') or ''}")
    if "promocion interna" in via:
        return "interna"
    return None


def _del_turno(opciones: list[Opcion], record: dict[str, Any] | None) -> list[Opcion]:
    turno = _turno_de(record)
    if turno is None or not any(o.turno for o in opciones):
        return opciones
    return [o for o in opciones if o.turno in (None, turno)] or opciones


def _elegir(opciones: list[Opcion], record: dict[str, Any] | None) -> Opcion | None:
    if not record or len(opciones) < 2 or any(o.elige_aspirante for o in opciones):
        return None
    candidatas = _del_turno(_del_grupo(opciones, record), record)
    buscadas = _tokens(record.get("titulo"))
    if not buscadas:
        return None
    # Si la ficha nombra varias especialidades con programa propio ("Médico de admisión. 3
    # Odontología. 1"), no hay un único programa. Se mira solo lo que distingue a cada
    # opción: las palabras que no aparecen en ninguna otra.
    propias_de = {id(o): _nombre(o) for o in candidatas}
    frecuencia: dict[str, int] = {}
    for tokens in propias_de.values():
        for token in tokens:
            frecuencia[token] = frecuencia.get(token, 0) + 1
    aciertos = [
        o for o in candidatas
        if {t for t in propias_de[id(o)] if frecuencia[t] == 1} & buscadas
    ]
    if len(aciertos) > 1:
        return None
    puntuadas = []
    for opcion in candidatas:
        propias = _nombre(opcion)
        if not propias:
            continue
        comunes = len(buscadas & propias)
        puntuadas.append((comunes / len(buscadas), comunes / len(propias), opcion))
    if not puntuadas:
        return None
    puntuadas.sort(key=lambda item: (item[0], item[1]), reverse=True)
    mejor = puntuadas[0]
    if mejor[0] < 0.6:
        return None
    if len(puntuadas) > 1 and puntuadas[1][:2] == mejor[:2]:
        return None
    return mejor[2]


def _evidencia(opcion: Opcion) -> str:
    bloque = opcion.bloques[0]
    prefijo = f"{bloque.titulo}: " if bloque.titulo else ""
    return clean_text(prefijo + bloque.primera)[:300]


def extraer_temario(
    text: str, record: dict[str, Any] | None = None
) -> tuple[dict[str, Any] | None, list[str]]:
    """Devuelve (temario, avisos). ``temario`` es None si el texto no incluye programa."""
    unidades, por_parrafos = _unidades(text)
    avisos: list[str] = []
    validas: list[tuple[list[Bloque], bool]] = []
    for region in _regiones(unidades):
        parsed = _bloques(unidades, por_parrafos, region)
        if parsed is not None:
            validas.append(parsed)
    if not validas:
        sin_encabezado = _region_sin_encabezado(unidades)
        parsed = _bloques(unidades, por_parrafos, sin_encabezado) if sin_encabezado else None
        if parsed is not None:
            validas.append(parsed)
    if not validas:
        flat = clean_text(text)
        if len(flat) < 6000 and _REMITE.search(flat):
            boletin = next(
                (b for b in _BOLETIN.findall(flat) if "Estado" not in b), "boletín citado"
            )
            avisos.append(
                f"el texto solo anuncia la convocatoria: las bases, y el temario si lo hay, "
                f"están en el «{boletin}»"
            )
        return None, avisos

    con_tema = any(ct for _, ct in validas)
    programas = _agrupar([bloque for bloques, _ in validas for bloque in bloques])
    principales = [p for p in programas if not p.secundario] or programas
    for programa in programas:
        if programa not in principales:
            nombre = next(
                (h.rstrip(":. ") for h in programa.bloques[0].previos if _es_inicio(h)),
                programa.etiqueta or programa.bloques[0].titulo or "otro temario",
            )
            avisos.append(
                f"las bases incluyen además «{nombre}» "
                f"({sum(b.temas for b in programa.bloques)} temas), un temario de méritos u "
                "opcional que no se cuenta"
            )
    opciones: list[Opcion] = []
    por_especialidad = _por_especialidad([b for p in principales for b in p.bloques])
    opciones.extend(por_especialidad)
    for programa in [] if por_especialidad else principales:
        propias = _opciones(programa.bloques)
        for opcion in propias:
            opcion.turno = programa.turno
        if len(principales) > 1 and programa.etiqueta:
            for opcion in propias:
                opcion.programa = (
                    programa.etiqueta if len(propias) == 1
                    else f"{programa.etiqueta}: {opcion.programa}"
                )
        opciones.extend(propias)
    elegida = opciones[0] if len(opciones) == 1 else _elegir(opciones, record)
    confianza = 0.9 if con_tema else 0.75

    data: dict[str, Any] = {"temas": None, "programa": None, "bloques": None}
    if elegida is not None:
        data["temas"] = elegida.temas
        data["programa"] = elegida.programa if len(opciones) > 1 else None
        data["bloques"] = [bloque.resumen() for bloque in elegida.bloques]
        if len(opciones) > 1:
            confianza = min(confianza, 0.8)
        if any(bloque.huecos for bloque in elegida.bloques):
            confianza -= 0.15
            avisos.append("la numeración del temario tiene saltos; revisa el anexo en las bases")
        data["evidencia"] = _evidencia(elegida)
    else:
        elige = opciones[0].elige_aspirante
        # Con la ficha de la plaza, solo cuentan los programas de su subgrupo.
        posibles = opciones if elige else _del_grupo(opciones, record)
        minimo = min(o.temas for o in posibles)
        maximo = max(o.temas for o in posibles)
        data["evidencia"] = _evidencia(posibles[0])
        n = len(posibles)
        if minimo == maximo:
            # Todas las opciones suman lo mismo: el número de temas es seguro aunque el
            # contenido dependa del área o de la plaza.
            data["temas"] = minimo
        else:
            data["rango"] = [minimo, maximo]
        cuantos = f"{minimo} temas" if minimo == maximo else f"entre {minimo} y {maximo} temas"
        if elige:
            avisos.append(
                f"el temario incluye {n} áreas a elegir por el aspirante; con cualquiera son "
                f"{minimo} temas"
                if minimo == maximo
                else f"el temario depende del área que elija cada aspirante: {cuantos}"
            )
        elif minimo == maximo:
            sujeto = "esta convocatoria agrupa" if record else "las bases incluyen"
            avisos.append(
                f"{sujeto} {n} programas distintos, todos de {minimo} temas; el contenido "
                "depende de la plaza"
            )
        elif record:
            avisos.append(
                f"esta convocatoria agrupa {n} programas posibles ({cuantos}); busca en las "
                "bases el de tu especialidad"
            )
        else:
            avisos.append(
                f"las bases incluyen {n} programas distintos ({cuantos}); analiza la "
                "convocatoria por su referencia para saber cuál corresponde a la plaza"
            )
    if len(opciones) > 1:
        data["opciones"] = [
            {"programa": opcion.programa, "temas": opcion.temas} for opcion in opciones
        ]
    data["a_elegir"] = any(o.elige_aspirante for o in opciones)
    data["confianza"] = round(confianza, 2)
    return data, avisos
