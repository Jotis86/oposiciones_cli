"""Renderizado JSON. stdout solo lleva el resultado; stderr, errores y avisos."""

from __future__ import annotations

import json
from typing import Any

from .errors import OposicionesError


def render(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def render_line(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)


def render_error(error: OposicionesError) -> str:
    return json.dumps(error.to_payload(), ensure_ascii=False, separators=(",", ":"))
