"""Progreso de las esperas largas: descargar el PAG, leer el BOE y guardar el índice.

Quien no sabe que el CLI lee cientos de anuncios del BOE no entiende por qué tarda. Mientras
se construye el índice se dibuja en stderr una línea por fase, con barra y tiempo restante:

    PAG        ✓ 10.114 convocatorias                         4 s
    BOE días   [██████████████████████████████]  100%  39/39
    BOE        [██████████░░░░░░░░░░░░░░░░░░░░]   34%  256/753 anuncios · quedan ~5 min

Solo se dibuja si stderr es una terminal. En pipes, cron, launchd o el MCP no se escribe nada
(salvo un aviso de una línea cuando hay muchos anuncios), para no ensuciar la salida ni los
logs. ``OPOSICIONES_PROGRESO=0`` lo desactiva y ``=1`` lo fuerza.
"""

from __future__ import annotations

import os
import shutil
import sys
import time
from typing import TextIO

ANCHO_TITULO = 10


def interactivo(stream: TextIO | None = None) -> bool:
    forzado = os.environ.get("OPOSICIONES_PROGRESO")
    if forzado in ("0", "1"):
        return forzado == "1"
    stream = stream or sys.stderr
    return bool(getattr(stream, "isatty", lambda: False)())


def _miles(valor: int) -> str:
    return f"{valor:,}".replace(",", ".")


def duracion(segundos: float) -> str:
    """12 -> "12 s", 95 -> "2 min"."""
    if segundos < 60:
        return f"{max(1, round(segundos))} s"
    return f"{round(segundos / 60)} min"


class Paso:
    """Una fase sin total conocido (descargar el PAG, guardar el índice): "…" y luego ✓."""

    def __init__(self, titulo: str, texto: str, stream: TextIO | None = None,
                 activo: bool | None = None) -> None:
        self.stream = stream or sys.stderr
        self.activo = interactivo(self.stream) if activo is None else activo
        self.titulo = titulo
        self.inicio = time.monotonic()
        if self.activo:
            self.stream.write(f"{titulo:<{ANCHO_TITULO}} {texto}…")
            self.stream.flush()

    def fin(self, resumen: str) -> None:
        if not self.activo:
            return
        tiempo = duracion(time.monotonic() - self.inicio)
        self.stream.write(f"\r\x1b[K{self.titulo:<{ANCHO_TITULO}} ✓ {resumen} · {tiempo}\n")
        self.stream.flush()

    def falla(self, motivo: str) -> None:
        if self.activo:
            self.stream.write(f"\r\x1b[K{self.titulo:<{ANCHO_TITULO}} ✗ {motivo}\n")
            self.stream.flush()


class Barra:
    """Una fase con total conocido: barra, porcentaje, cuenta y tiempo restante.

    El tiempo restante se calcula con el ritmo real (lo que ya está en caché va rápido; lo
    nuevo, al ritmo de peticiones al BOE), no con una cifra fija.
    """

    def __init__(self, titulo: str, total: int, unidad: str = "",
                 stream: TextIO | None = None, activo: bool | None = None,
                 aviso: str | None = None) -> None:
        self.stream = stream or sys.stderr
        self.activo = interactivo(self.stream) if activo is None else activo
        self.titulo = titulo
        self.total = max(0, total)
        self.unidad = unidad
        self.n = 0
        self.inicio = time.monotonic()
        self._dibujado = 0.0
        self.terminada = False
        if not self.activo and aviso:
            # Sin terminal (cron, pipes): una sola línea para que se entienda la espera.
            self.stream.write(aviso + "\n")
            self.stream.flush()

    def avanza(self, n: int) -> None:
        self.n = min(max(0, n), self.total)
        if not self.activo:
            return
        ahora = time.monotonic()
        if self.n < self.total and ahora - self._dibujado < 0.1:
            return
        self._dibujado = ahora
        self.stream.write("\r\x1b[K" + self.linea())
        self.stream.flush()

    def fin(self, resumen: str | None = None) -> None:
        if not self.activo or self.terminada:
            return
        self.terminada = True
        self.n = self.total
        tiempo = duracion(time.monotonic() - self.inicio)
        if resumen:
            texto = f"{self.titulo:<{ANCHO_TITULO}} ✓ {resumen} · {tiempo}"
        else:
            texto = self.linea(restante=False)
        self.stream.write("\r\x1b[K" + texto + "\n")
        self.stream.flush()

    def restante(self) -> str | None:
        transcurrido = time.monotonic() - self.inicio
        if self.n < 3 or transcurrido < 1 or self.n >= self.total:
            return None
        segundos = transcurrido / self.n * (self.total - self.n)
        return "menos de 1 min" if segundos < 60 else f"~{duracion(segundos)}"

    def linea(self, restante: bool = True) -> str:
        ancho_terminal = shutil.get_terminal_size((100, 24)).columns
        cuenta = f"{_miles(self.n)}/{_miles(self.total)}" + (f" {self.unidad}" if self.unidad
                                                             else "")
        cola = ""
        if restante:
            queda = self.restante()
            cola = f" · quedan {queda}" if queda else ""
        fijo = ANCHO_TITULO + 1 + 2 + 2 + 5 + 2 + len(cuenta) + len(cola)
        ancho = max(10, min(30, ancho_terminal - fijo - 1))
        hechos = round(ancho * self.n / self.total) if self.total else ancho
        porcentaje = round(100 * self.n / self.total) if self.total else 100
        barra = "█" * hechos + "░" * (ancho - hechos)
        return (f"{self.titulo:<{ANCHO_TITULO}} [{barra}] {porcentaje:>3}%  {cuenta}{cola}")[
            : ancho_terminal - 1
        ]


def cabecera(texto: str, stream: TextIO | None = None) -> None:
    """Una línea que explica qué va a pasar y cuánto suele tardar (solo en terminal)."""
    stream = stream or sys.stderr
    if interactivo(stream):
        stream.write(texto + "\n")
        stream.flush()
