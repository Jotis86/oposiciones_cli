"""Utilidades compartidas por los comandos."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .. import config
from ..db import Index, grupo_filtro
from ..errors import NotFoundError, UsageError
from ..niveles import AVISO_NIVEL, AVISO_SIN_GRUPO, Nivel, resolver_nivel, resolver_turno
from ..normalize import iso_date
from ..normalize import today as today_madrid
from ..providers.pag import compact
from ..runtime import fail


def apply_output(
    state: Any,
    output_format: str | None,
    fields: str | None,
    page: int,
) -> None:
    """Aplica las opciones de salida que también se aceptan después del comando."""
    if output_format is not None:
        if output_format not in {"json", "table", "text", "csv"}:
            fail(UsageError("--format debe ser json, table, text o csv"))
        state.output_format = output_format
    if fields:
        state.fields = fields
    if page < 1:
        fail(UsageError("--page debe ser mayor o igual que 1"))
    state.page = page


def tipo_filter(incluir_bolsas: bool, tipo: str | None = None) -> str:
    if tipo:
        value = tipo.casefold()
        if value in {"convocatoria", "convocatorias"}:
            return "convocatoria"
        if value in {"bolsa", "bolsas"}:
            return "bolsa"
        if value in {"todas", "todo"}:
            return "todas"
        raise UsageError("--tipo debe ser convocatoria, bolsa o todas")
    return "todas" if incluir_bolsas else "convocatoria"


def source_info(index: Index) -> dict[str, Any]:
    raw = index.meta().get("source")
    if not raw:
        return {"name": "PAG - Buscador de convocatorias de empleo público"}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"name": "PAG - Buscador de convocatorias de empleo público"}


def list_payload(
    records: list[dict[str, Any]],
    total: int,
    *,
    state: Any,
    source: dict[str, Any] | None = None,
    key: str = "convocatorias",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        key: [compact(record) for record in records],
        "count": len(records),
        "total": total,
        "page": state.page,
        "source": source or {},
    }
    if extra:
        payload.update(extra)
    return payload


def parse_iso(value: str | None, label: str) -> str | None:
    if not value:
        return None
    parsed = iso_date(value)
    if not parsed:
        raise UsageError(f"{label} debe ser una fecha ISO (YYYY-MM-DD)")
    return parsed


def get_record(index: Index, referencia: str) -> dict[str, Any]:
    record = index.get(referencia)
    if record is None:
        record = index.get_by_boe(referencia)
    if record is None:
        raise NotFoundError(f"no hay ninguna convocatoria con referencia {referencia}")
    return record


def pdf_cache_path(state: Any, url: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    return state.cache.root / "pdf" / f"{digest}.pdf"


def warn_grupo(state: Any, grupo: str | None) -> None:
    """Avisa por stderr cuando el grupo pedido no existe en el PAG y se usa un equivalente."""
    aviso = grupo_filtro(grupo)[1]
    if aviso and aviso not in state.warnings:
        state.warnings.append(aviso)


def filtros_personales(
    state: Any,
    mi_nivel: str | None,
    turno: str | None,
    *,
    sin_grupo: bool = False,
    grupo: str | None = None,
) -> tuple[Nivel | None, str | None]:
    """Valida ``--mi-nivel`` y ``--turno``. Con ``--mi-nivel`` añade el aviso de que el
    filtro es orientativo; con ``--incluir-sin-grupo``, que esas convocatorias no dicen grupo."""
    try:
        nivel = resolver_nivel(mi_nivel)
        turno_filtro = resolver_turno(turno)
    except UsageError as error:
        fail(error)
    if nivel is not None and AVISO_NIVEL not in state.warnings:
        state.warnings.append(AVISO_NIVEL)
    if sin_grupo and (nivel is not None or grupo) and AVISO_SIN_GRUPO not in state.warnings:
        state.warnings.append(AVISO_SIN_GRUPO)
    return nivel, turno_filtro


def today_iso() -> str:
    return today_madrid().isoformat()


def limit_offset(state: Any, limit: int) -> int:
    return max(0, (state.page - 1) * limit)


def ensure_pdf_extra() -> None:
    try:
        import pypdf  # noqa: F401
    except ImportError as exc:
        raise UsageError("para analizar PDFs instala el extra: " + config.PDF_INSTALL) from exc
