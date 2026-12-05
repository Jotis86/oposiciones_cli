from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from oposiciones.cli import app

runner = CliRunner()


def invoke(built_index, tmp_path: Path, args: list[str]):
    return runner.invoke(
        app,
        [
            "--cache-dir",
            str(built_index.path.parent),
            "--data-dir",
            str(tmp_path / "data"),
            *args,
        ],
    )


def test_invalid_group(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["buscar", "x", "--grupo", "Z9"])
    assert result.exit_code == 2


def test_invalid_sort(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["buscar", "x", "--sort", "raro"])
    assert result.exit_code == 2


def test_invalid_date(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["buscar", "x", "--desde", "ayer"])
    assert result.exit_code == 2


def test_invalid_stats_dimension(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["stats", "--por", "color"])
    assert result.exit_code == 2


def test_detalle_not_found(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["detalle", "9999"])
    assert result.exit_code == 4


def test_comparar_not_found(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["comparar", "1001", "9999"])
    assert result.exit_code == 4


def test_analizar_without_target(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["analizar"])
    assert result.exit_code == 2


def test_favoritos_clear_requires_yes(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["favoritos", "clear"])
    assert result.exit_code == 2


def test_cache_clear_invalid_source(built_index, tmp_path):
    result = invoke(
        built_index, tmp_path, ["cache", "clear", "--yes", "--source", "raro"]
    )
    assert result.exit_code == 2


def test_favoritos_remove_missing(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["favoritos", "remove", "9999"])
    assert result.exit_code == 4
