from __future__ import annotations

import json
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


def test_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip()


def test_dashboard():
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    assert "oposiciones - convocatorias" in result.output
    assert "oposiciones nuevas" in result.output
    assert "oposiciones actualizar" in result.output


def test_nuevas(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["nuevas", "--dias", "7", "--limit", "5"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["total"] == 3
    assert len(payload["convocatorias"]) == 3
    assert all(item["tipo"] == "CONVOCATORIA" for item in payload["convocatorias"])


def test_buscar_table(built_index, tmp_path):
    result = invoke(
        built_index,
        tmp_path,
        ["buscar", "administrativo", "--grupo", "C1", "--format", "table"],
    )
    assert result.exit_code == 0, result.output
    assert "1003" in result.output
    assert "referencia" in result.output


def test_detalle(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["detalle", "1001"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["referencia"] == "1001"
    assert payload["plazas"]["convocadas"] == 4


def test_plazos(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["plazos", "--dias", "30"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert {item["referencia"] for item in payload["plazos"]} == {"1001", "1003"}


def test_stats(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["stats", "--por", "comunidad"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["totales"]["convocatorias"] == 3
    assert payload["totales"]["plazas"] == 289


def test_favoritos(built_index, tmp_path):
    added = invoke(
        built_index,
        tmp_path,
        ["favoritos", "add", "1001", "--nota", "mirar", "--tag", "test"],
    )
    assert added.exit_code == 0, added.output

    listed = invoke(built_index, tmp_path, ["favoritos", "list", "--format", "table"])
    assert listed.exit_code == 0, listed.output
    assert "1001" in listed.output
    assert "mirar" in listed.output

    output = tmp_path / "favoritos.csv"
    exported = invoke(
        built_index,
        tmp_path,
        ["favoritos", "export", "--out", str(output), "--format", "csv"],
    )
    assert exported.exit_code == 0, exported.output
    assert output.is_file()
    assert "1001" in output.read_text(encoding="utf-8")


def test_offline_without_index(tmp_path):
    result = runner.invoke(
        app,
        [
            "--cache-dir",
            str(tmp_path / "empty"),
            "--data-dir",
            str(tmp_path / "data"),
            "--offline",
            "nuevas",
        ],
    )
    assert result.exit_code == 5
    assert "offline" in result.output.lower()


def test_bad_format(built_index, tmp_path):
    result = invoke(built_index, tmp_path, ["buscar", "x", "--format", "xml"])
    assert result.exit_code == 2
