from __future__ import annotations

import json
import stat
from datetime import date

from typer.testing import CliRunner

from oposiciones import web
from oposiciones.cli import app
from oposiciones.plazos import PLAZO_ESTIMADO

runner = CliRunner()


def _record(**extra):
    record = {
        "referencia": "BOE-A-2026-1",
        "titulo": "Administrativo",
        "organismo": "Ayuntamiento de Prueba",
        "descripcion": "",
        "requisitos": "  ",
        "titulacion": "Bachiller",
        "tipo": "CONVOCATORIA",
        "estado": "abierto",
        "cierre": "2027-01-10",
        "plazas": {"convocadas": 2, "libres": 2, "discapacidad_general": 1},
        "plazos": [
            {"plazo_id": PLAZO_ESTIMADO, "inicio": "2026-12-01", "fin": "2027-01-10"},
        ],
        "disposiciones": [
            {"id": "1", "descripcion": "Resolución", "fuente": "BOP", "interno": "x"},
            "no-dict",
        ],
        "enlaces": {"pdf": "https://www.boe.es/x.pdf", "info": ""},
        "raw": {"texto": "no debe salir", "grupo_origen": "anuncio"},
    }
    record.update(extra)
    return record


def test_ficha_no_exporta_raw_y_limpia_vacios():
    item = web.ficha(_record())
    assert "raw" not in item
    assert "texto" not in json.dumps(item)
    assert item["descripcion"] is None
    assert item["requisitos"] is None
    assert item["enlaces"] == {"pdf": "https://www.boe.es/x.pdf", "info": None}
    assert item["fuente"] == "BOE"
    assert item["grupo_origen"] == "anuncio"
    assert item["plazas"] == 2
    assert item["plazas_discapacidad"] == 1
    assert item["plazas_detalle"]["libres"] == 2


def test_ficha_plazos_y_disposiciones():
    item = web.ficha(_record())
    assert item["plazos"] == [
        {"inicio": "2026-12-01", "fin": "2027-01-10", "estimado": True, "mas_informacion": None}
    ]
    assert item["cierre_estimado"] is True
    assert item["disposiciones"] == [
        {
            "id": "1",
            "descripcion": "Resolución",
            "fuente": "BOP",
            "fecha_disposicion": None,
            "fecha_publicacion": None,
            "mas_informacion": None,
        }
    ]


def test_construir_ordena_y_resume():
    docs = web.construir(
        [_record(referencia="B"), _record(referencia="A", estado="proximo")],
        fuente={"name": "PAG", "url": "u", "fetched_at": "t", "cached": True},
        cobertura_boe=None,
        base=date(2026, 12, 20),
        indice_actualizado="2026-12-19T07:30:00+0100",
    )
    assert set(docs) == {"meta.json", "convocatorias.json", "indice.json"}
    meta = docs["meta.json"]
    assert meta["schema_version"] == web.SCHEMA_VERSION
    assert meta["estados_a_fecha"] == "2026-12-20"
    assert meta["indice_actualizado"] == "2026-12-19T07:30:00+0100"
    assert meta["fuente_pag"] == {"name": "PAG", "url": "u", "fetched_at": "t"}
    assert meta["totales"]["convocatorias"] == 2
    assert meta["totales"]["por_estado"] == {"abierto": 1, "proximo": 1}
    assert meta["aviso"] and meta["atribucion"]
    assert "2026-12-25" in meta["festivos_nacionales"]
    assert "2027-01-06" in meta["festivos_nacionales"]
    assert "2026-12-24" not in meta["festivos_nacionales"]
    refs = [item["referencia"] for item in docs["convocatorias.json"]["convocatorias"]]
    assert refs == ["A", "B"]
    indice = docs["indice.json"]
    assert indice["campos"] == list(web.INDICE_CAMPOS)
    assert set(indice["filas"][0]) == set(web.INDICE_CAMPOS)


def test_escribir_atomico_y_legible(tmp_path):
    destino = tmp_path / "out"
    escritos = web.escribir(destino, {"a.json": {"x": "ñ"}})
    assert escritos == [{"fichero": "a.json", "bytes": len('{"x":"ñ"}'.encode()) + 1}]
    assert json.loads((destino / "a.json").read_text(encoding="utf-8")) == {"x": "ñ"}
    assert stat.S_IMODE((destino / "a.json").stat().st_mode) == 0o644
    assert [p.name for p in destino.iterdir()] == ["a.json"]


def test_index_records_coincide_con_search(built_index):
    records = built_index.records(tipo="todas")
    found, total = built_index.search(tipo="todas", limit=1000)
    assert len(records) == total
    assert [r["referencia"] for r in records] == sorted(r["referencia"] for r in found)
    by_ref = {r["referencia"]: r for r in found}
    for record in records:
        assert record["plazos"] == by_ref[record["referencia"]]["plazos"]
        assert record["estado"] == by_ref[record["referencia"]]["estado"]


def test_index_records_sin_indice(tmp_path):
    from oposiciones.db import Index

    assert Index(tmp_path / "nada.db").records() == []


def test_cli_exportar(built_index, tmp_path):
    out = tmp_path / "web"
    result = runner.invoke(
        app,
        [
            "--cache-dir",
            str(built_index.path.parent),
            "--data-dir",
            str(tmp_path / "data"),
            "exportar",
            "--out",
            str(out),
            "--incluir-bolsas",
        ],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload["schema_version"] == web.SCHEMA_VERSION
    assert {f["fichero"] for f in payload["ficheros"]} == {
        "meta.json",
        "convocatorias.json",
        "indice.json",
    }
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    fichas = json.loads((out / "convocatorias.json").read_text(encoding="utf-8"))
    assert meta["seleccion"] == {"solo_vigentes": True, "incluye_bolsas": True, "requisitos": False}
    assert meta["totales"]["convocatorias"] == payload["convocatorias"]
    assert len(fichas["convocatorias"]) == payload["convocatorias"] > 0
    assert all("raw" not in item for item in fichas["convocatorias"])


def test_ficha_descarta_enlaces_que_no_son_url():
    record = _record(enlaces={"pdf": "Resolución 2867/2026, de 18 de noviembre", "web": "https://x.es"})
    assert web.ficha(record)["enlaces"] == {"pdf": None, "web": "https://x.es"}


def test_analisis_publico():
    payload = {
        "extraido": {
            "titulacion": {"valor": "Grado", "confianza": 0.7, "evidencia": "Estar en posesión…"},
            "tasa": {"valor": 30.5, "confianza": 0.8},
            "plazas": None,
            "requisitos": ["Tener 16 años"],
            "pruebas": [],
            "temario": {"temas": 60, "programa": None, "bloques": [{"titulo": "General", "desde": 1, "hasta": 60, "temas": 60}]},
        },
        "warnings": ["no se ha podido determinar el número de plazas"],
        "texto": "no debe salir",
        "fuente": {"tipo": "pdf", "url": "https://x.es/b.pdf", "ruta": "/Users/alguien/cache/b.pdf"},
    }
    analisis = web.analisis_publico(payload)
    assert analisis["titulacion"] == {"valor": "Grado", "confianza": 0.7, "evidencia": "Estar en posesión…"}
    assert analisis["tasa"]["valor"] == 30.5
    assert analisis["plazas"] is None
    assert analisis["temario"]["temas"] == 60
    assert analisis["fuente"] == {"tipo": "pdf", "url": "https://x.es/b.pdf"}
    assert "ruta" not in json.dumps(analisis) and "no debe salir" not in json.dumps(analisis)
    assert web.analisis_publico(None) is None


def test_construir_con_analisis():
    docs = web.construir(
        [_record(referencia="A"), _record(referencia="B")],
        fuente={},
        cobertura_boe=None,
        analisis={"A": {"extraido": {}, "warnings": []}},
    )
    fichas = {f["referencia"]: f for f in docs["convocatorias.json"]["convocatorias"]}
    assert fichas["A"]["analisis"]["requisitos"] == []
    assert fichas["B"]["analisis"] is None
    assert docs["meta.json"]["seleccion"]["requisitos"] is True
    sin = web.construir([_record()], fuente={}, cobertura_boe=None)
    assert "analisis" not in sin["convocatorias.json"]["convocatorias"][0]
    assert sin["meta.json"]["seleccion"]["requisitos"] is False


def test_cli_exportar_requisitos(built_index, tmp_path, monkeypatch):
    from oposiciones.commands import exportar
    from oposiciones.errors import UpstreamError

    llamadas = []

    def falso(state, record, texto):
        llamadas.append(record["referencia"])
        if len(llamadas) == 1:
            raise UpstreamError("caído")
        if len(llamadas) == 2:
            raise ImportError("pypdf")
        return {"extraido": {"requisitos": ["uno"]}, "warnings": [], "fuente": {"tipo": "boe"}}

    monkeypatch.setattr(exportar, "_from_record", falso)
    out = tmp_path / "web"
    result = runner.invoke(
        app,
        ["--cache-dir", str(built_index.path.parent), "--data-dir", str(tmp_path / "data"),
         "exportar", "--out", str(out), "--requisitos"],
    )
    assert result.exit_code == 0, result.output
    assert "1 fichas sin análisis" in result.stderr
    assert "instala el extra pdf" in result.stderr
    fichas = json.loads((out / "convocatorias.json").read_text(encoding="utf-8"))["convocatorias"]
    analizadas = [f for f in fichas if f["analisis"]]
    assert len(analizadas) == len(fichas) - 2
    assert analizadas[0]["analisis"]["requisitos"] == ["uno"]


def test_analizar_pdf_que_no_es_url(tmp_path):
    from oposiciones.commands.analizar import _from_record
    from oposiciones.errors import UsageError

    record = {"referencia": "1", "enlaces": {"pdf": "Resolución 2867/2026, de 18 de noviembre"}}
    try:
        _from_record(None, record, False)
    except UsageError as error:
        assert "no tiene PDF" in error.message
    else:
        raise AssertionError("debería fallar con UsageError")


def test_publicadas_por_semana():
    base = date(2026, 12, 20)  # domingo: la semana actual empieza el lunes 14
    records = [
        {"fecha_publicacion": "2026-12-14"},  # semana actual: no cuenta (incompleta)
        {"fecha_publicacion": "2026-12-13"},  # semana del 7
        {"fecha_publicacion": "2026-12-07"},
        {"fecha_publicacion": "2026-11-30"},  # semana del 30
        {"fecha_publicacion": "2026-11-01"},  # fuera de la cobertura del BOE
        {"fecha_publicacion": None},
    ]
    semanas = web.publicadas_por_semana(records, base=base, desde=date(2026, 11, 9), semanas=6)
    assert [s["semana"] for s in semanas] == ["2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30", "2026-12-07"]
    assert {s["semana"]: s["convocatorias"] for s in semanas}["2026-12-07"] == 2
    assert {s["semana"]: s["convocatorias"] for s in semanas}["2026-11-30"] == 1
    sin_cobertura = web.publicadas_por_semana(records, base=base, desde=None, semanas=2)
    assert [s["semana"] for s in sin_cobertura] == ["2026-11-30", "2026-12-07"]
