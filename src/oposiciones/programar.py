"""Actualización diaria automática: tarea de launchd en macOS; en otros sistemas, la línea de
cron que hay que añadir a mano (no se toca el crontab del usuario)."""

from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import oposiciones

ETIQUETA = "es.oposiciones-cli.actualizar"
Ejecutor = Callable[[list[str]], Any]


def _ejecutar(argumentos: list[str]) -> Any:
    return subprocess.run(argumentos, check=False, capture_output=True, text=True)


def ruta_plist(home: Path | None = None) -> Path:
    return (home or Path.home()) / "Library" / "LaunchAgents" / f"{ETIQUETA}.plist"


def orden(cache_dir: Path, data_dir: Path) -> list[str]:
    """La orden que se programa: actualizar el índice y revisar los seguimientos."""
    return [sys.executable, "-m", "oposiciones", "--cache-dir", str(cache_dir),
            "--data-dir", str(data_dir), "actualizar", "--seguimientos"]


def _entorno() -> dict[str, str]:
    """Si el paquete se ejecuta desde el repositorio (no instalado), launchd necesita su ruta."""
    raiz = Path(oposiciones.__file__).resolve().parent.parent
    if "site-packages" in str(raiz):
        return {}
    return {"PYTHONPATH": str(raiz)}


def plist(cache_dir: Path, data_dir: Path, hora: int, minuto: int) -> bytes:
    datos: dict[str, Any] = {
        "Label": ETIQUETA,
        "ProgramArguments": orden(cache_dir, data_dir),
        # Si el Mac está dormido a esa hora, launchd la ejecuta al despertar.
        "StartCalendarInterval": {"Hour": hora, "Minute": minuto},
        "RunAtLoad": False,
        "StandardOutPath": str(cache_dir / "actualizar.log"),
        "StandardErrorPath": str(cache_dir / "actualizar.log"),
    }
    entorno = _entorno()
    if entorno:
        datos["EnvironmentVariables"] = entorno
    return plistlib.dumps(datos)


def linea_cron(cache_dir: Path, data_dir: Path, hora: int, minuto: int) -> str:
    comando = " ".join(f"'{parte}'" for parte in orden(cache_dir, data_dir))
    prefijo = " ".join(f"{k}='{v}'" for k, v in _entorno().items())
    return f"{minuto} {hora} * * * {prefijo + ' ' if prefijo else ''}{comando} >> " \
           f"'{cache_dir / 'actualizar.log'}' 2>&1"


def programar(
    cache_dir: Path, data_dir: Path, hora: int, minuto: int, *,
    sistema: str = sys.platform, home: Path | None = None, ejecutar: Ejecutor = _ejecutar,
) -> dict[str, Any]:
    if sistema != "darwin":
        return {"programado": False, "sistema": sistema,
                "cron": linea_cron(cache_dir, data_dir, hora, minuto),
                "instrucciones": "añade esta línea con `crontab -e`"}
    destino = ruta_plist(home)
    destino.parent.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    dominio = f"gui/{os.getuid()}"
    ejecutar(["launchctl", "bootout", dominio, str(destino)])  # por si ya estaba cargada
    destino.write_bytes(plist(cache_dir, data_dir, hora, minuto))
    resultado = ejecutar(["launchctl", "bootstrap", dominio, str(destino)])
    error = getattr(resultado, "returncode", 0)
    return {"programado": error == 0, "sistema": "macOS (launchd)", "plist": str(destino),
            "hora": f"{hora:02d}:{minuto:02d}", "log": str(cache_dir / "actualizar.log"),
            **({"error": getattr(resultado, "stderr", "")[:300]} if error else {})}


def desprogramar(
    *, sistema: str = sys.platform, home: Path | None = None, ejecutar: Ejecutor = _ejecutar,
) -> dict[str, Any]:
    if sistema != "darwin":
        return {"programado": False, "instrucciones": "quita la línea con `crontab -e`"}
    destino = ruta_plist(home)
    existia = destino.exists()
    ejecutar(["launchctl", "bootout", f"gui/{os.getuid()}", str(destino)])
    destino.unlink(missing_ok=True)
    return {"programado": False, "eliminado": existia, "plist": str(destino)}


def estado(home: Path | None = None) -> dict[str, Any]:
    destino = ruta_plist(home)
    if not destino.exists():
        return {"programado": False}
    datos = plistlib.loads(destino.read_bytes())
    intervalo = datos.get("StartCalendarInterval") or {}
    return {"programado": True, "plist": str(destino),
            "hora": f"{intervalo.get('Hour', 0):02d}:{intervalo.get('Minute', 0):02d}"}
