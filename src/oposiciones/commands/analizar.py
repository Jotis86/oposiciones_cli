"""`oposiciones analizar`: extracción determinista de requisitos."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer

from ..errors import UsageError
from ..providers import boe
from ..providers import pdf as pdf_provider
from ..providers.correcciones import corregir
from ..runtime import emit, ensure_index, fail, state_of
from .common import apply_output, get_record, pdf_cache_path


def _is_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def _from_boe(
    state: Any,
    boe_id: str,
    texto: bool,
    record: dict[str, Any] | None = None,
) -> dict[str, Any]:
    document = boe.fetch_document(state.fetcher, boe_id)
    # Lo que el BOE corrigió después ("donde dice… debe decir…"), ya comprobado al indexar.
    cambios = ((record or {}).get("raw") or {}).get("sustituciones") or []
    contenido = corregir(document["texto"], [{"dudosa": False, "sustituciones": cambios}])
    payload = pdf_provider.analyze_text(contenido, record)
    payload["referencia"] = None
    payload["fuente"] = {
        "tipo": "boe",
        "boe_id": document["boe_id"],
        "url": document["url_html"],
        "titulo": document["titulo"],
    }
    if texto:
        payload["texto"] = document["texto"]
    return payload


def _from_pdf(state: Any, path: Path, record: dict[str, Any] | None, texto: bool) -> dict[str, Any]:
    payload = pdf_provider.analyze_pdf(path, record)
    payload["referencia"] = record.get("referencia") if record else None
    if texto:
        payload["texto"] = pdf_provider.extract_text(path)
    return payload


def _from_record(state: Any, record: dict[str, Any], texto: bool) -> dict[str, Any]:
    boe_id = record.get("boe_id") or boe.extract_boe_id(
        (record.get("enlaces") or {}).get("pdf")
    )
    if boe_id:
        payload = _from_boe(state, boe_id, texto, record)
        payload["referencia"] = record.get("referencia")
        payload["titulo"] = record.get("titulo")
        return payload

    pdf_url = (record.get("enlaces") or {}).get("pdf")
    # El PAG a veces pone el título de la resolución en lugar de la URL del PDF.
    if not pdf_url or not _is_url(pdf_url):
        raise UsageError(
            "la convocatoria no tiene PDF ni documento del BOE; "
            "pasa --pdf con la ruta o URL de las bases"
        )
    path = pdf_cache_path(state, pdf_url)
    state.fetcher.download_binary(pdf_url, path)
    payload = _from_pdf(state, path, record, texto)
    payload["fuente"] = {"tipo": "pdf", "url": pdf_url, "ruta": str(path)}
    return payload


def register(app: typer.Typer) -> None:
    @app.command("analizar", rich_help_panel="Avanzado")
    def analizar(
        ctx: typer.Context,
        fuente: Annotated[
            str | None,
            typer.Argument(
                help="Referencia del PAG (223601), ID del BOE (BOE-A-...), ruta o URL de un PDF."
            ),
        ] = None,
        referencia: Annotated[
            str | None,
            typer.Option(
                "--referencia",
                help="Referencia del PAG (223601) o ID del BOE (BOE-A-...).",
            ),
        ] = None,
        pdf: Annotated[
            str | None, typer.Option("--pdf", help="Ruta o URL de un PDF.")
        ] = None,
        guardar: Annotated[
            bool, typer.Option("--guardar", help="Guarda el análisis en la base local.")
        ] = False,
        texto: Annotated[
            bool, typer.Option("--texto", help="Incluye el texto completo extraído.")
        ] = False,
        output_format: Annotated[
            str | None, typer.Option("--format", help="json (defecto), table, text o csv.")
        ] = None,
        fields: Annotated[
            str | None, typer.Option("--fields", help="Columnas para table o csv.")
        ] = None,
        page: Annotated[int, typer.Option("--page", help="Página de resultados.")] = 1,
    ) -> None:
        """Extrae plazas, plazo, titulación, grupo, tasa y requisitos."""
        state = state_of(ctx)
        apply_output(state, output_format, fields, page)
        target = pdf or referencia or fuente
        if not target:
            fail(UsageError("indica una referencia, --referencia o --pdf"))

        def run():
            payload: dict[str, Any]

            if pdf:
                if _is_url(pdf):
                    boe_id = boe.extract_boe_id(pdf)
                    if boe_id:
                        payload = _from_boe(state, boe_id, texto)
                    else:
                        path = pdf_cache_path(state, pdf)
                        state.fetcher.download_binary(pdf, path)
                        payload = _from_pdf(state, path, None, texto)
                        payload["fuente"] = {"tipo": "pdf", "url": pdf, "ruta": str(path)}
                else:
                    payload = _from_pdf(state, Path(pdf), None, texto)
            else:
                assert target is not None
                if target.upper().startswith("BOE-"):
                    payload = _from_boe(state, target, texto)
                elif _is_url(target):
                    boe_id = boe.extract_boe_id(target)
                    if boe_id:
                        payload = _from_boe(state, boe_id, texto)
                    else:
                        path = pdf_cache_path(state, target)
                        state.fetcher.download_binary(target, path)
                        payload = _from_pdf(state, path, None, texto)
                        payload["fuente"] = {"tipo": "pdf", "url": target, "ruta": str(path)}
                else:
                    index = ensure_index(state)
                    record = get_record(index, target)
                    payload = _from_record(state, record, texto)

            if guardar:
                ref = payload.get("referencia")
                if ref:
                    state.user.save_analysis(str(ref), payload)
                    payload["guardado"] = True
                else:
                    state.warnings.append(
                        "no se guardó el análisis: no hay una referencia de convocatoria"
                    )
            return payload

        emit(run, state)
