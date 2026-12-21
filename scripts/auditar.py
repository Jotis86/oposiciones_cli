"""Auditoría de precisión de `analizar` y de las fichas del BOE con convocatorias reales.

Uso (desde la raíz del repositorio):

    ./scripts/auditar.sh                  # todos los casos; descarga del BOE lo que falte
    ./scripts/auditar.sh --offline        # solo con la caché local
    ./scripts/auditar.sh --referencia 218520 --detalle

Los casos están en ``tests/auditoria/casos.json``: referencias, una ficha mínima del PAG y los
valores esperados. Los textos se descargan del BOE (con el ritmo de peticiones del CLI) y quedan
en la caché; no se guardan en el repositorio.

- ``verificado``: comprobado contra el PAG o a mano. Si cambia, es un error y el script sale
  con código 1 (salvo los fallos conocidos).
- ``regresion``: lo que daba el código, sin verificar. Si cambia, se señala para revisarlo.

Las fichas que se construyen con los anuncios del BOE (organismo, provincia, plazas, grupo,
plazo) se auditan con ``tests/auditoria/boe_fichas.json``: todos sus valores son verificados a
mano. Un ``null`` donde se esperaba un valor se cuenta aparte (no inventa); un valor distinto,
o uno donde se esperaba ``null``, es un error.

Ejecútalo antes y después de tocar ``providers/pdf.py``, ``providers/temario.py`` o
``providers/boe_convocatorias.py``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from oposiciones import config
from oposiciones.cache import Cache
from oposiciones.errors import OposicionesError
from oposiciones.http import Fetcher
from oposiciones.providers import boe, boe_convocatorias
from oposiciones.providers.pdf import analyze_text

RAIZ = Path(__file__).resolve().parent.parent
CASOS = RAIZ / "tests" / "auditoria" / "casos.json"
CASOS_BOE = RAIZ / "tests" / "auditoria" / "boe_fichas.json"
CAMPOS_BOE = (
    "organismo", "ambito", "provincia", "comunidad", "plazas", "grupo", "grupos",
    "grupo_incompleto", "plazo", "plazo_desde", "turnos",
)
CAMPOS = ("plazas", "grupo", "plazo", "tasa", "temario", "sin_ficha_plazas", "sin_ficha_grupo")
# Sin ficha, un `null` es aceptable (la herramienta no inventa); un valor distinto es un error.
NULL_ACEPTABLE = {"sin_ficha_plazas", "sin_ficha_grupo"}


def registro(caso: dict[str, Any]) -> dict[str, Any]:
    """Ficha del PAG con la forma que espera `analyze_text`."""
    ficha = caso["ficha"]
    return {
        "referencia": caso["referencia"],
        "boe_id": caso["boe_id"],
        "titulo": ficha.get("titulo"),
        "organismo": ficha.get("organismo"),
        "grupo_codigo": ficha.get("grupo_codigo"),
        "titulacion": ficha.get("titulacion"),
        "via": ficha.get("via"),
        "viagrupo": ficha.get("viagrupo"),
        "plazas": ficha.get("plazas") or {},
        "plazos": [{"mas_informacion": ficha.get("plazo_info") or ""}],
    }


def _valor(extraido: dict[str, Any], campo: str) -> Any:
    dato = extraido.get(campo)
    return dato.get("valor") if isinstance(dato, dict) else None


def _plazo(plazo: dict[str, Any] | None) -> dict[str, Any] | None:
    if not plazo:
        return None
    if plazo.get("meses"):
        return {"meses": plazo["meses"]}
    if plazo.get("dias") is not None:
        return {"dias": plazo["dias"], "tipo": plazo["tipo"]}
    return {"fin_texto": plazo["fin_texto"]} if plazo.get("fin_texto") else None


def _temario(temario: dict[str, Any] | None) -> Any:
    if not temario:
        return None
    return temario["temas"] if temario.get("temas") is not None else temario.get("rango")


def analizar(texto: str, caso: dict[str, Any]) -> dict[str, Any]:
    """Valores que da hoy el código para un caso, como `analizar --referencia`."""
    con_ficha = analyze_text(texto, registro(caso))["extraido"]
    valores = {
        "plazas": _valor(con_ficha, "plazas"),
        "grupo": _valor(con_ficha, "grupo"),
        "plazo": _plazo(con_ficha.get("plazo")),
        "tasa": _valor(con_ficha, "tasa"),
        "temario": _temario(con_ficha.get("temario")),
    }
    if "sin_ficha_plazas" in caso["verificado"] or "sin_ficha_grupo" in caso["verificado"]:
        sin_ficha = analyze_text(texto)["extraido"]
        valores["sin_ficha_plazas"] = _valor(sin_ficha, "plazas")
        valores["sin_ficha_grupo"] = _valor(sin_ficha, "grupo")
    return valores


def _igual(campo: str, esperado: Any, obtenido: Any) -> bool:
    if campo in ("grupo", "sin_ficha_grupo") and esperado == "C1" and obtenido == "B":
        return True  # el PAG no distingue B de C1
    return bool(esperado == obtenido)


def comparar(caso: dict[str, Any], valores: dict[str, Any]) -> list[tuple[str, str, Any, Any]]:
    """(campo, estado, esperado, obtenido). Estados: ok, null, error, igual, cambia."""
    filas = []
    for campo, esperado in caso["verificado"].items():
        obtenido = valores.get(campo)
        if _igual(campo, esperado, obtenido):
            estado = "ok"
        elif obtenido is None and campo in NULL_ACEPTABLE:
            estado = "null"
        else:
            estado = "error"
        filas.append((campo, estado, esperado, obtenido))
    for campo, esperado in caso.get("regresion", {}).items():
        obtenido = valores.get(campo)
        filas.append((campo, "igual" if esperado == obtenido else "cambia", esperado, obtenido))
    return filas


def ficha_boe(documento: dict[str, Any]) -> dict[str, Any]:
    """Valores de la ficha que se construye con un anuncio del BOE, como al actualizar."""
    publicado = date.fromisoformat(documento["fecha_publicacion"])
    r = boe_convocatorias.registro({"boe_id": documento["boe_id"]}, documento, publicado)
    raw = r["raw"]
    grupos = raw.get("grupos") or ([r["grupo_codigo"]] if r["grupo_codigo"] else [])
    return {
        "organismo": r["organismo"],
        "ambito": r["ambito"],
        "provincia": r["provincia"] or None,
        "comunidad": r["comunidad"] or None,
        "plazas": r["plazas"]["convocadas"],
        "grupo": r["grupo_codigo"],
        "grupos": grupos,
        "grupo_incompleto": bool(raw.get("grupo_incompleto")) if grupos else None,
        "plazo": raw.get("plazo"),
        "plazo_desde": raw.get("plazo_desde"),
        "turnos": {
            turno: cuantas
            for turno, cuantas in {**r["plazas"], **raw["turnos"]}.items()
            if cuantas and turno != "convocadas"
        } or None,
    }


def comparar_boe(
    caso: dict[str, Any], valores: dict[str, Any]
) -> list[tuple[str, str, Any, Any]]:
    """(campo, estado, esperado, obtenido). ``null``: no se extrajo lo que había (aceptable,
    no inventa); ``error``: un valor distinto o un valor donde no lo había."""
    filas = []
    for campo, esperado in caso["verificado"].items():
        obtenido = valores.get(campo)
        if esperado == obtenido:
            estado = "ok"
        elif obtenido in (None, []) and esperado not in (None, []):
            estado = "null"
        else:
            estado = "error"
        filas.append((campo, estado, esperado, obtenido))
    return filas


def auditar_boe(
    fetcher: Fetcher, args: argparse.Namespace
) -> tuple[list[tuple[str, str, str, Any, Any]], int]:
    """Audita las fichas del BOE. Devuelve los errores y el número de casos."""
    if not args.casos_boe.is_file():
        return [], 0
    datos = json.loads(args.casos_boe.read_text(encoding="utf-8"))
    conocidos = {(c["boe_id"], c["campo"]) for c in datos.get("conocidos", [])}
    casos = [c for c in datos["casos"] if not args.referencia or c["boe_id"] in args.referencia]
    resumen: dict[str, Counter[str]] = {campo: Counter() for campo in CAMPOS_BOE}
    fallos, nulos, sin_documento = [], [], []
    for caso in casos:
        try:
            documento = boe.fetch_document(fetcher, caso["boe_id"])
        except OposicionesError as error:
            sin_documento.append((caso["boe_id"], error.message))
            continue
        for campo, estado, esperado, obtenido in comparar_boe(caso, ficha_boe(documento)):
            if estado == "error" and (caso["boe_id"], campo) in conocidos:
                estado = "conocido"
            resumen[campo][estado] += 1
            linea = (caso["boe_id"], campo, estado, esperado, obtenido)
            if estado == "error":
                fallos.append(linea)
            elif estado == "null":
                nulos.append(linea)
            if args.detalle:
                print(f"  {caso['boe_id']} {campo:17} {estado:8} esperado={esperado!r} "
                      f"obtenido={obtenido!r}")
    if not casos:
        return [], 0
    print(f"\nFichas del BOE: {len(casos)} casos ({datos.get('fecha')})\n")
    print(f"{'campo':17} {'ok':>4} {'null':>5} {'error':>6} {'conocido':>9}")
    for campo in CAMPOS_BOE:
        c = resumen[campo]
        if sum(c.values()):
            print(f"{campo:17} {c['ok']:>4} {c['null']:>5} {c['error']:>6} {c['conocido']:>9}")
    for titulo, lineas in (("ERRORES en fichas del BOE", fallos),
                           ("Sin extraer (no se inventa, pero se pierde)", nulos)):
        if lineas:
            print(f"\n{titulo}:")
            for boe_id, campo, _, esperado, obtenido in lineas:
                print(f"  {boe_id} {campo}: esperado {esperado!r}, obtenido {obtenido!r}")
    if sin_documento:
        print("\nSin documento (no se cuentan):")
        for boe_id, motivo in sin_documento:
            print(f"  {boe_id}: {motivo}")
    return fallos, len(casos)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auditoría de precisión de `analizar`.")
    parser.add_argument("--casos", type=Path, default=CASOS)
    parser.add_argument("--casos-boe", type=Path, default=CASOS_BOE)
    parser.add_argument("--cache-dir", type=Path, default=config.default_cache_dir())
    parser.add_argument("--offline", action="store_true", help="Solo con la caché local.")
    parser.add_argument(
        "--referencia", action="append", help="Solo estas referencias (o ids BOE-A-…)."
    )
    parser.add_argument("--muestra", choices=("ajuste", "control", "temario"))
    parser.add_argument("--detalle", action="store_true", help="Muestra cada comparación.")
    args = parser.parse_args(argv)

    datos = json.loads(args.casos.read_text(encoding="utf-8"))
    conocidos = {(c["referencia"], c["campo"]) for c in datos.get("conocidos", [])}
    casos = [
        c for c in datos["casos"]
        if (not args.referencia or c["referencia"] in args.referencia)
        and (not args.muestra or c["muestra"] == args.muestra)
    ]
    fetcher = Fetcher(Cache(args.cache_dir), offline=args.offline)
    resumen: dict[str, Counter[str]] = {campo: Counter() for campo in CAMPOS}
    fallos, cambios, sin_documento = [], [], []
    for caso in casos:
        try:
            documento = boe.fetch_document(fetcher, caso["boe_id"])
        except OposicionesError as error:
            sin_documento.append((caso["referencia"], error.message))
            continue
        for campo, estado, esperado, obtenido in comparar(caso, analizar(documento["texto"], caso)):
            clave = (caso["referencia"], campo)
            if estado == "error" and clave in conocidos:
                estado = "conocido"
            resumen[campo][estado] += 1
            linea = (caso["referencia"], campo, estado, esperado, obtenido)
            if estado == "error":
                fallos.append(linea)
            elif estado == "cambia":
                cambios.append(linea)
            if args.detalle:
                print(f"  {caso['referencia']:>8} {campo:17} {estado:8} esperado={esperado!r} "
                      f"obtenido={obtenido!r}")

    print(f"Auditoría de `analizar`: {len(casos)} casos ({datos.get('fecha')})\n")
    print(f"{'campo':17} {'ok':>4} {'null':>5} {'error':>6} {'conocido':>9} {'igual':>6} "
          f"{'cambia':>7}")
    for campo in CAMPOS:
        c = resumen[campo]
        if sum(c.values()):
            print(f"{campo:17} {c['ok']:>4} {c['null']:>5} {c['error']:>6} {c['conocido']:>9} "
                  f"{c['igual']:>6} {c['cambia']:>7}")
    print("\nok/null/error: valores verificados (null solo se acepta sin ficha). "
          "igual/cambia: regresión sin verificar.")
    for titulo, lineas in (("ERRORES (valores verificados)", fallos),
                           ("Cambios a revisar (sin verificar)", cambios)):
        if lineas:
            print(f"\n{titulo}:")
            for referencia, campo, _, esperado, obtenido in lineas:
                print(f"  {referencia} {campo}: esperado {esperado!r}, obtenido {obtenido!r}")
    if sin_documento:
        print("\nSin documento (no se cuentan):")
        for referencia, motivo in sin_documento:
            print(f"  {referencia}: {motivo}")
    fallos_boe, _ = auditar_boe(fetcher, args)
    return 1 if fallos or fallos_boe else 0


if __name__ == "__main__":
    sys.exit(main())
