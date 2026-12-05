"""Oposiciones CLI: convocatorias de empleo público en España."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version


def package_version() -> str | None:
    try:
        return version("oposiciones-cli")
    except PackageNotFoundError:
        return None
