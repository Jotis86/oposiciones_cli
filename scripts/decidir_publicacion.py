"""Decide si una ejecución de `web.yml` tiene que publicar. Solo biblioteca estándar.

Las que se lanzan a mano publican siempre. Las automáticas (las de Vercel, `programado`, y las
reservas de GitHub, `schedule`):

- no hacen nada si hoy ya se ha publicado con el BOE del día;
- publican si ya está el sumario del BOE de hoy;
- si el BOE no contesta, insisten un par de minutos; si contesta que no hay sumario, no;
- sin sumario lo dejan para el siguiente intento, salvo el último, que publica con lo que haya
  (domingos y días sin BOE) si hoy no se ha publicado nada.

Con «hoy ya se ha publicado» no basta que una ejecución acabe en verde: también acaban así las que
deciden no hacer nada. Se miran los pasos ``PASO_PUBLICAR`` y ``PASO_CON_BOE`` del trabajo. Las pruebas de
Telegram (``PASO_PRUEBA``) no cuentan: no mandan el mensaje del día y, si contaran, no saldría.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import time as reloj
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, time, timezone
from typing import Any
from zoneinfo import ZoneInfo

MADRID = ZoneInfo("Europe/Madrid")
# Nombres de pasos de web.yml (lo comprueba tests/test_decidir_publicacion.py).
PASO_PUBLICAR = "Publicar"
PASO_CON_BOE = "Anotar que lleva el BOE de hoy"
PASO_PRUEBA = "Anotar que es una prueba de Telegram"
# El último de los horarios de GitHub.
ULTIMA_RESERVA = "17 9 * * *"
SUMARIO = "https://www.boe.es/datosabiertos/api/boe/sumario/{:%Y%m%d}"
UA = "oposiciones-cli/0.1 (+https://github.com/Jotis86/oposiciones_cli)"

# Pausas entre intentos si el BOE no contesta. Con ESPERA por intento, algo más de dos minutos como mucho:
# el trabajo «comprobar» de web.yml tiene cinco.
PAUSAS = (10, 20, 30)
ESPERA = 20

Leer = Callable[[str, dict[str, str]], Any]


def leer_json(url: str, cabeceras: dict[str, str]) -> Any:
    peticion = urllib.request.Request(url, headers={"User-Agent": UA, **cabeceras})
    with urllib.request.urlopen(peticion, timeout=ESPERA) as respuesta:
        return json.load(respuesta)


def decidir(
    *, manual: bool, ultimo: bool, publicada: bool, con_boe: bool, hay_boe: bool | None
) -> tuple[bool, str]:
    if manual:
        return True, "lanzada a mano: se publica siempre"
    if con_boe:
        return False, "hoy ya se ha publicado con el BOE del día"
    if hay_boe:
        return True, "ya está el sumario del BOE de hoy"
    falta = "el BOE no contesta" if hay_boe is None else "no está el sumario del BOE"
    if not ultimo:
        return False, f"{falta}: se deja para el siguiente intento"
    if publicada:
        return False, f"{falta} y hoy ya se ha publicado sin él"
    return True, f"{falta}, pero es el último intento: se publica con lo que haya"


def hay_sumario(
    ahora: datetime, leer: Leer = leer_json, esperar: Callable[[float], None] = reloj.sleep
) -> bool | None:
    """Si está el sumario de hoy; ``None`` si no se ha podido saber.

    El BOE contesta 404 si ese día no hay sumario o aún no está: no se insiste. Si no contesta o
    da un 5xx, sí."""
    url = SUMARIO.format(ahora.astimezone(MADRID))
    for pausa in (*PAUSAS, None):
        try:
            datos = leer(url, {"Accept": "application/json"})
            return bool(datos["data"]["sumario"]["diario"])
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return False
            fallo, insistir = f"HTTP {error.code}", error.code >= 500
        except (OSError, http.client.HTTPException) as error:
            fallo, insistir = type(error).__name__, True
        except (ValueError, KeyError, TypeError) as error:
            fallo, insistir = type(error).__name__, False
        if not insistir or pausa is None:
            break
        print(f"El BOE no contesta ({fallo}): se vuelve a intentar en {pausa} s")
        esperar(pausa)
    print(f"::warning::No se ha podido mirar el sumario del BOE ({fallo})")
    return None


def publicaciones_de_hoy(
    ahora: datetime, repo: str, token: str, esta: str, leer: Leer = leer_json
) -> tuple[bool, bool]:
    """(publicada, publicada con el BOE del día) por otra ejecución de hoy en main."""
    medianoche = datetime.combine(ahora.astimezone(MADRID).date(), time(), MADRID)
    desde = medianoche.astimezone(timezone.utc)
    api = f"https://api.github.com/repos/{repo}/actions"
    cabeceras = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}"}
    consulta = urllib.parse.urlencode(
        {"branch": "main", "created": f">={desde:%Y-%m-%dT%H:%M:%SZ}", "per_page": 100}
    )
    hechos: set[str] = set()
    try:
        ejecuciones = leer(f"{api}/workflows/web.yml/runs?{consulta}", cabeceras)["workflow_runs"]
        for ejecucion in ejecuciones:
            if str(ejecucion["id"]) == esta:
                continue
            trabajos = leer(f"{api}/runs/{ejecucion['id']}/jobs?per_page=100", cabeceras)["jobs"]
            pasos = {
                paso["name"]
                for trabajo in trabajos
                for paso in trabajo.get("steps") or []
                if paso.get("conclusion") == "success"
            }
            if PASO_PRUEBA in pasos:
                continue
            hechos |= pasos
            if PASO_CON_BOE in hechos:
                break
    except (OSError, ValueError, KeyError, TypeError) as error:
        # Mejor publicar dos veces que ninguna; Telegram no repite, tiene su propia lista.
        print(f"::warning::No se ha podido ver si hoy ya se ha publicado ({type(error).__name__})")
    return PASO_PUBLICAR in hechos, PASO_CON_BOE in hechos


def main(
    ahora: datetime | None = None,
    leer: Leer = leer_json,
    esperar: Callable[[float], None] = reloj.sleep,
) -> int:
    ahora = ahora or datetime.now(timezone.utc)
    entorno = os.environ
    programado = entorno.get("PROGRAMADO") or "no"
    manual = entorno.get("GITHUB_EVENT_NAME") != "schedule" and programado == "no"
    ultimo = programado == "ultimo" or entorno.get("RESERVA") == ULTIMA_RESERVA
    publicada = con_boe = False
    if not manual:
        publicada, con_boe = publicaciones_de_hoy(
            ahora, entorno["GITHUB_REPOSITORY"], entorno["GH_TOKEN"], entorno["GITHUB_RUN_ID"], leer
        )
    # A mano, o si ya se ha publicado con él, da igual: no se le pregunta.
    hay_boe = None if manual or con_boe else hay_sumario(ahora, leer, esperar)
    publicar, motivo = decidir(
        manual=manual, ultimo=ultimo, publicada=publicada, con_boe=con_boe, hay_boe=hay_boe
    )
    print(f"publicar={'sí' if publicar else 'no'}: {motivo}")
    with open(entorno["GITHUB_OUTPUT"], "a", encoding="utf-8") as salida:
        salida.write(f"publicar={str(publicar).lower()}\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
