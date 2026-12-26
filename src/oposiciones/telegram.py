"""Mensaje diario para el canal de Telegram con las convocatorias nuevas de la web.

Lee ``web/data/convocatorias.json``, lo mismo que ya se ha publicado (nunca el PAG). No es un
comando del CLI: ``python -m oposiciones.telegram`` imprime el mensaje, y solo con ``--enviar``,
que usa ``.github/workflows/web.yml``, se manda.

Es nuevo lo que no está en la lista de enviadas, no lo que lleva la fecha de hoy. La lista no se
poda: si un boletín falla un día y vuelve al siguiente, sus convocatorias no se repiten. Una
fuente que aparece por primera vez se da por vista sin enviarla.

La clave del bot va en la URL de la API y httpx la incluye en sus excepciones y en sus logs: de
un fallo solo se cuenta el tipo, nunca la excepción ni la dirección.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import re
import sys
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from . import config
from .normalize import parse_date, today
from .web import _DIARIO, ATRIBUCION

SITIO = "https://opositai.es"
DATOS = Path("web/data/convocatorias.json")
# Telegram cuenta el texto que se ve, en unidades UTF-16, y hace caso como mucho a 100 formatos.
MAX_TEXTO = 4096
MAX_FORMATOS = 100
# Cabe una escala con su especialidad: «…, especialidad Resto de especialidades (Servicio de…)».
MAX_PUESTO = 140
ABIERTAS = ("abierto", "proximo")
ESTATALES = "Estatales"
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic")
MESES_LARGOS = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
    "octubre", "noviembre", "diciembre",
)
AVISO_ESTIMADA = "≈ cierre estimado: confírmalo en el boletín"
# Quien no trabaja ya en la Administración no se puede presentar.
SOLO_INTERNA = "solo promoción interna"
SOLO_INTERNA_FRASE = "solo de promoción interna"
DESPEDIDA = "¡Mucho ánimo con el estudio! 💪"

# Los mismos nombres que enseña la web (``web/src/lib/formato.ts``).
_COMUNIDADES = {
    "MADRID, COMUNIDAD DE": "Comunidad de Madrid",
    "MURCIA, REGIÓN DE": "Región de Murcia",
    "RIOJA, LA": "La Rioja",
    "BALEARS, ILLES": "Illes Balears",
    "ASTURIAS, PRINCIPADO DE": "Asturias",
    "NAVARRA, COMUNIDAD FORAL DE": "Navarra",
    "CASTILLA Y LEÓN": "Castilla y León",
    "CASTILLA-LA MANCHA": "Castilla-La Mancha",
    "PAÍS VASCO": "País Vasco",
    "CIUDAD DE MELILLA": "Melilla",
    "CIUDAD DE CEUTA": "Ceuta",
}
_REAPERTURA = "Reapertura para algunas de estas plazas: "

Ficha = dict[str, Any]


# --------------------------------------------------------------------------- lista de enviadas


@dataclass
class Lista:
    """Referencias ya enviadas (o dadas por vistas), las dudosas y las fuentes conocidas."""

    enviadas: set[str] = field(default_factory=set)
    # Telegram no contestó: puede que llegaran. No se reenvían.
    en_duda: set[str] = field(default_factory=set)
    fuentes: set[str] = field(default_factory=set)

    @classmethod
    def leer(cls, ruta: Path) -> Lista | None:
        """``None`` si no hay lista o no se puede leer."""
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            return cls(*(set(map(str, datos[k])) for k in ("enviadas", "en_duda", "fuentes")))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def guardar(self, ruta: Path) -> None:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        datos = {k: sorted(getattr(self, k)) for k in ("enviadas", "en_duda", "fuentes")}
        temporal = ruta.with_suffix(".tmp")
        temporal.write_text(json.dumps(datos, ensure_ascii=False) + "\n", encoding="utf-8")
        temporal.replace(ruta)


def _refs(fichas: Iterable[Ficha]) -> set[str]:
    return {str(f["referencia"]) for f in fichas}


def fuentes_nuevas(fichas: Sequence[Ficha], lista: Lista) -> dict[str, int]:
    """Da por vistas las convocatorias de cada fuente desconocida. Devuelve cuántas por fuente."""
    nuevas: dict[str, int] = {}
    for fuente in sorted({str(f.get("fuente")) for f in fichas} - lista.fuentes):
        suyas = _refs(f for f in fichas if str(f.get("fuente")) == fuente)
        lista.enviadas |= suyas
        lista.fuentes.add(fuente)
        nuevas[fuente] = len(suyas)
    return nuevas


def novedades(fichas: Iterable[Ficha], lista: Lista) -> list[Ficha]:
    vistas = lista.enviadas | lista.en_duda
    return [f for f in fichas if f.get("estado") in ABIERTAS and f["referencia"] not in vistas]


def ultima_fecha(fichas: Iterable[Ficha]) -> tuple[date | None, list[Ficha]]:
    """Las convocatorias abiertas o por abrir de la última fecha de publicación."""
    vivas = [f for f in fichas if f.get("estado") in ABIERTAS and f.get("fecha_publicacion")]
    ultima = max((f["fecha_publicacion"] for f in vivas), default=None)
    return parse_date(ultima), [f for f in vivas if f["fecha_publicacion"] == ultima]


# ------------------------------------------------------------------------------------- mensaje


def _numero(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _plural(n: int, uno: str, varios: str) -> str:
    return f"{_numero(n)} {uno if n == 1 else varios}"


def _dia(d: date) -> str:
    return f"{d.day} {MESES[d.month - 1]}"


def _recortar(texto: str, largo: int) -> str:
    texto = " ".join(texto.split())
    if len(texto) <= largo:
        return texto
    return texto[: largo - 1].rsplit(" ", 1)[0].rstrip(" ,;:.(") + "…"


def _grupo(ficha: Ficha) -> str:
    """Bajo qué título va: el nombre de su comunidad o, si es para toda España, estatales."""
    comunidad = ficha.get("comunidad")
    if ficha.get("ambito") == "NACIONAL" and not comunidad:
        return ESTATALES
    if not comunidad:
        return "Internacional" if ficha.get("ambito") == "INTERNACIONAL" else "Sin ubicación"
    return _COMUNIDADES.get(comunidad) or str(comunidad).title()


def _enlace(ficha: Ficha, texto: str, sitio: str) -> str:
    url = f"{sitio}/convocatoria/{quote(str(ficha['referencia']), safe='')}/"
    return f'<a href="{html.escape(url)}">{html.escape(texto)}</a>'


def _puesto(ficha: Ficha) -> str:
    titulo = str(ficha.get("titulo") or "").removeprefix(_REAPERTURA)
    return _recortar(titulo, MAX_PUESTO) or str(ficha["referencia"])


def _organismo(ficha: Ficha) -> str:
    """Abreviado: con el departamento entero («Gobierno Vasco, Gobernanza, Administración Digital y
    Autogobierno») cabían menos convocatorias."""
    organismo = re.sub(r"^Ayuntamiento de ", "Ayto. de ", str(ficha.get("organismo") or ""))
    return re.sub(r"^(Gobierno Vasco|Junta de Castilla y León), .+", r"\1", organismo)


def _datos(ficha: Ficha, cada_una: bool = False, laboral: bool = False) -> list[str]:
    """Organismo, turno, grupo, plazas y cierre. El dato que falta se omite."""
    partes = [html.escape(o)] if (o := _organismo(ficha)) else []
    if ficha.get("via") == "Promoción interna":
        partes.append(SOLO_INTERNA)
    if laboral:
        partes.append("personal laboral")
    # Si solo se sabe el grupo de una parte de las plazas, no se dice.
    grupos = [] if ficha.get("grupo_incompleto") else ficha.get("grupos") or []
    grupos = [ficha["grupo_codigo"]] if ficha.get("grupo_codigo") else grupos
    if grupos:
        partes.append(html.escape("/".join("AP" if g == "SIN" else str(g) for g in grupos)))
    if ficha.get("plazas"):
        plazas = _plural(ficha["plazas"], "plaza", "plazas")
        partes.append(plazas + (" cada una" if cada_una else ""))
    cierre = parse_date(ficha.get("cierre"))
    if cierre:
        partes.append(f"{'≈' if ficha.get('cierre_estimado') else 'cierra el'} {_dia(cierre)}")
    return partes


def _linea(iguales: Sequence[Ficha], sitio: str, laboral: bool = False) -> str:
    """Una convocatoria, o varias distintas que se leerían igual, cada una con su enlace."""
    primera, *otras = iguales
    puesto = _enlace(primera, _puesto(primera), sitio)
    cuantas = f"{len(iguales)} convocatorias"
    if len(otras) == 1:
        # El nombre lleva a la primera y «2 convocatorias», a la segunda.
        puesto += f" ({_enlace(otras[0], cuantas, sitio)})"
    elif otras:
        enlaces = ", ".join(_enlace(f, f"{n}.ª", sitio) for n, f in enumerate(otras, start=2))
        puesto += f" ({cuantas}: {enlaces})"
    return "• " + " · ".join([puesto, *_datos(primera, bool(otras), laboral)])


def _juntar_iguales(fichas: Iterable[Ficha]) -> list[list[Ficha]]:
    """Junta las que saldrían con el mismo texto: seguidas parecían un mensaje repetido."""
    juntas: dict[tuple[str, ...], list[Ficha]] = {}
    for ficha in fichas:
        clave = (_puesto(ficha), *_datos(ficha, laboral=bool(ficha.get("laboral"))))
        juntas.setdefault(clave, []).append(ficha)
    return list(juntas.values())


def _lineas(juntas: Sequence[Sequence[Ficha]], sitio: str) -> list[str]:
    """«Personal laboral» solo se dice si otra tiene el mismo puesto y organismo: si no, parecen repetidas."""
    veces = Counter((_puesto(j[0]), _organismo(j[0])) for j in juntas)
    return [
        _linea(j, sitio, bool(j[0].get("laboral")) and veces[_puesto(j[0]), _organismo(j[0])] > 1)
        for j in juntas
    ]


def _citas(fichas: Iterable[Ficha]) -> list[str]:
    """La cita de cada fuente que sale en el mensaje, con su enlace."""
    siglas = {str(f.get("fuente")) for f in fichas}
    siglas = {f"({_DIARIO.get(s, s)})" for s in siglas}
    return [
        f'<a href="{html.escape(a["url"])}">{html.escape(a["cita"])}</a>'
        for a in ATRIBUCION
        if any(s in a["nombre"] for s in siglas)
    ]


def largo_visible(mensaje: str) -> int:
    texto = html.unescape(re.sub(r"<[^>]+>", "", mensaje))
    return len(texto.encode("utf-16-le")) // 2


def _cabe(mensaje: str) -> bool:
    formatos = mensaje.count("<a ") + mensaje.count("<b>")
    return largo_visible(mensaje) <= MAX_TEXTO and formatos <= MAX_FORMATOS


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _saludo(momento: datetime) -> str:
    """Según la hora española: GitHub lanza el workflow cuando puede, a veces por la tarde."""
    hora = momento.astimezone(ZoneInfo("Europe/Madrid")).hour
    if hora < 14:
        return "¡Buenos días"
    return "¡Buenas tardes" if hora < 21 else "¡Buenas noches"


def _de_interna(fichas: Sequence[Ficha], plazas: int) -> str:
    """Cuántas de las plazas de hoy son solo para quien ya trabaja en la Administración."""
    if all(f.get("via") == "Promoción interna" for f in fichas):
        return f", {'todas ' if plazas > 1 or len(fichas) > 1 else ''}{SOLO_INTERNA_FRASE}"
    con_interna = [f for f in fichas if "promoción interna" in str(f.get("via") or "").lower()]
    # En las que son solo de promoción interna cuentan todas; en las mixtas, las de ese turno.
    suyas = [
        f.get("plazas" if f.get("via") == "Promoción interna" else "plazas_internas")
        for f in con_interna
    ]
    internas = sum(n or 0 for n in suyas)
    if not internas:
        return ""
    minimo = "al menos " if None in suyas else ""
    return f", {minimo}{_numero(internas)} de ellas {SOLO_INTERNA_FRASE}"


def _introduccion(fichas: Sequence[Ficha], dia: date) -> str:
    totales = f"<b>{_plural(len(fichas), 'convocatoria nueva', 'convocatorias nuevas')}</b>"
    plazas = sum(f.get("plazas") or 0 for f in fichas)
    if plazas:
        # Si alguna no dice cuántas plazas tiene, el total es un mínimo.
        minimo = "" if all(f.get("plazas") is not None for f in fichas) else "al menos "
        totales += f" con {minimo}<b>{_plural(plazas, 'plaza', 'plazas')}</b>"
    totales += _de_interna(fichas, plazas)
    toca = "Tócala" if len(fichas) == 1 else "Toca la que te interese"
    return (
        f"👋 <b>{_saludo(_ahora())}, opositores!</b>\n"
        f"Hoy traemos {totales}. {toca} para ver los requisitos y el plazo.\n\n"
        f"📅 {dia.day} de {MESES_LARGOS[dia.month - 1]}"
    )


def componer(fichas: Sequence[Ficha], *, dia: date, sitio: str, prueba: bool = False) -> str:
    """El mensaje en HTML. Si no caben todas, el sitio se reparte por turnos entre los grupos."""
    grupos: dict[str, list[Ficha]] = {}
    for ficha in fichas:
        grupos.setdefault(_grupo(ficha), []).append(ficha)
    orden = sorted(grupos, key=lambda g: (g != ESTATALES, _sin_tildes(g)))
    for suyas in grupos.values():
        suyas.sort(key=lambda f: (-(f.get("plazas") or 0), str(f["referencia"])))
    juntas = {g: _juntar_iguales(grupos[g]) for g in orden}
    lineas = {g: _lineas(juntas[g], sitio) for g in orden}

    cabecera = _introduccion(fichas, dia)
    if prueba:
        cabecera = "<b>PRUEBA</b>\n\n" + cabecera
    # El aviso del cierre estimado va siempre: también vale para las que no han cabido.
    pie = "\n".join(
        [*_citas(fichas), AVISO_ESTIMADA, "Canal no oficial"]
    )

    def montar(puestas: dict[str, int]) -> str:
        bloques = [cabecera]
        for g in orden:
            if puestas[g]:
                bloques.append("\n".join([f"<b>{html.escape(g)}</b>", *lineas[g][: puestas[g]]]))
        faltan = {
            g: sum(map(len, juntas[g][puestas[g]:])) for g in orden if len(lineas[g]) > puestas[g]
        }
        if faltan:
            detalle = sorted(faltan.items(), key=lambda par: -par[1])
            bloques.append(
                f"y {_numero(sum(faltan.values()))} más en la web: "
                + ", ".join(f"{html.escape(g)} {n}" for g, n in detalle)
            )
        return "\n\n".join([*bloques, DESPEDIDA, pie])

    todas = montar({g: len(lineas[g]) for g in orden})
    if _cabe(todas):
        return todas
    # Una de cada grupo por turno. El grupo cuya siguiente no cabe se queda como está, para no
    # saltarse una con más plazas. Cada intento se mide con el pie y la línea de las que faltan.
    puestas = dict.fromkeys(orden, 0)
    activos = list(orden)
    while activos:
        for g in list(activos):
            intento = {**puestas, g: puestas[g] + 1}
            if puestas[g] < len(lineas[g]) and _cabe(montar(intento)):
                puestas = intento
            else:
                activos.remove(g)
    return montar(puestas)


def _sin_tildes(texto: str) -> str:
    return texto.translate(str.maketrans("ÁÉÍÓÚáéíóú", "AEIOUaeiou")).casefold()


# --------------------------------------------------------------------------------------- envío


class EnvioRechazado(Exception):
    """Seguro que no se ha enviado: se puede volver a intentar otro día."""


class EnvioDudoso(Exception):
    """No se sabe si se ha enviado: no hay que repetirlo."""


def enviar(
    texto: str,
    *,
    token: str,
    canal: str,
    sitio: str,
    transport: httpx.BaseTransport | None = None,
) -> None:
    """Un solo intento. Vuelve sin error solo si Telegram confirma el envío."""
    for nombre in ("httpx", "httpcore"):
        logging.getLogger(nombre).disabled = True
    cuerpo = {
        "chat_id": canal,
        "text": texto,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "Ver todas", "url": f"{sitio}/buscar/"}],
                [{"text": "🤖 Pregúntaselo a tu IA", "url": f"{sitio}/#conectar"}],
            ]
        },
    }
    # ``from None``: la excepción de httpx lleva la URL, y la URL lleva la clave.
    try:
        with httpx.Client(
            timeout=30, transport=transport, headers={"User-Agent": config.USER_AGENT}
        ) as cliente:
            respuesta = cliente.post(f"https://api.telegram.org/bot{token}/sendMessage", json=cuerpo)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.InvalidURL) as exc:
        raise EnvioRechazado(f"no se ha podido conectar ({type(exc).__name__})") from None
    except Exception as exc:
        raise EnvioDudoso(f"sin respuesta ({type(exc).__name__})") from None
    try:
        datos = respuesta.json()
    except ValueError:
        datos = None
    datos = datos if isinstance(datos, dict) else {}
    estado = respuesta.status_code
    if estado == 200 and datos.get("ok") is True:
        return
    if estado < 300 or estado >= 500:
        raise EnvioDudoso(f"respuesta HTTP {estado} sin confirmar")
    motivo = str(datos.get("description") or "sin explicación")
    motivo = motivo.replace(token, "***").replace(canal, "***")
    raise EnvioRechazado(f"HTTP {estado}: {motivo}")


# ---------------------------------------------------------------------------------- ejecución


def _aviso(texto: str, tipo: str = "warning") -> None:
    """Anotación de GitHub Actions; en una sola línea."""
    print(f"::{tipo}::Telegram: {' '.join(texto.split())}")


def _hay_que_guardar() -> None:
    """Le dice al workflow que la lista ha cambiado."""
    salida = os.environ.get("GITHUB_OUTPUT")
    if salida:
        with open(salida, "a", encoding="utf-8") as fichero:
            fichero.write("guardar=true\n")


def main(argv: Sequence[str] | None = None, *, transport: httpx.BaseTransport | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m oposiciones.telegram",
        description="Mensaje de Telegram con las convocatorias nuevas. Sin --enviar solo imprime "
        "el de la última fecha de publicación.",
    )
    parser.add_argument("--datos", type=Path, default=DATOS)
    parser.add_argument("--lista", type=Path, help="fichero con las referencias ya enviadas")
    parser.add_argument("--enviar", action="store_true", help="solo para el workflow")
    parser.add_argument(
        "--prueba", action="store_true",
        help="las de la última fecha de publicación, con PRUEBA arriba, al canal de "
        "TELEGRAM_CANAL_PRUEBA y sin tocar la lista",
    )
    args = parser.parse_args(argv)
    if args.enviar and not args.prueba and not args.lista:
        parser.error("--enviar necesita --lista o --prueba")

    sitio = (os.environ.get("SITE_URL") or SITIO).strip().rstrip("/")
    fichas: list[Ficha] = json.loads(args.datos.read_text(encoding="utf-8"))["convocatorias"]

    if not args.enviar:
        dia, ultimas = ultima_fecha(fichas)
        if dia:
            print(componer(ultimas, dia=dia, sitio=sitio, prueba=args.prueba))
        return 0

    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    # La prueba tiene su propio canal: si falta, no se usa el de verdad.
    cual = "TELEGRAM_CANAL_PRUEBA" if args.prueba else "TELEGRAM_CANAL"
    canal = os.environ.get(cual, "").strip()
    if not token or not canal:
        _aviso(f"falta TELEGRAM_TOKEN o {cual}; no se envía nada")
        return 0
    if args.prueba and canal.casefold() == os.environ.get("TELEGRAM_CANAL", "").strip().casefold():
        _aviso("TELEGRAM_CANAL_PRUEBA es el mismo canal que TELEGRAM_CANAL; no se envía nada")
        return 0

    if args.prueba:
        dia, ultimas = ultima_fecha(fichas)
        if not dia:
            _aviso("no hay convocatorias para la prueba")
            return 0
        texto = componer(ultimas, dia=dia, sitio=sitio, prueba=True)
        try:
            enviar(texto, token=token, canal=canal, sitio=sitio, transport=transport)
        except (EnvioRechazado, EnvioDudoso) as exc:
            _aviso(f"la prueba ha fallado: {exc}", "error")
            return 1
        print(f"Prueba enviada: {len(ultimas)} convocatorias")
        return 0

    lista = Lista.leer(args.lista)
    if lista is None:
        lista = Lista(enviadas=_refs(fichas), fuentes={str(f.get("fuente")) for f in fichas})
        lista.guardar(args.lista)
        _hay_que_guardar()
        _aviso(f"no había lista de enviadas; {len(fichas)} marcadas como vistas, sin enviar nada")
        return 0

    for fuente, cuantas in fuentes_nuevas(fichas, lista).items():
        lista.guardar(args.lista)
        _hay_que_guardar()
        _aviso(f"fuente nueva {fuente}: {cuantas} marcadas como vistas, sin enviarlas")

    nuevas = novedades(fichas, lista)
    if not nuevas:
        print("Sin convocatorias nuevas: no se envía nada")
        return 0
    texto = componer(nuevas, dia=today(), sitio=sitio)
    try:
        enviar(texto, token=token, canal=canal, sitio=sitio, transport=transport)
    except EnvioRechazado as exc:
        _aviso(f"no enviado, quedan pendientes {len(nuevas)}: {exc}", "error")
        return 1
    except EnvioDudoso as exc:
        lista.en_duda |= _refs(nuevas)
        _aviso(f"{exc}; {len(nuevas)} quedan en duda y no se reenvían: mira si han llegado")
    else:
        lista.enviadas |= _refs(nuevas)
        print(f"Enviado: {len(nuevas)} convocatorias nuevas")
    lista.guardar(args.lista)
    _hay_que_guardar()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
