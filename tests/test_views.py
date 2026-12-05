from __future__ import annotations

from types import SimpleNamespace

from oposiciones import views

PAYLOAD = {
    "convocatorias": [
        {
            "referencia": "1001",
            "fecha_publicacion": "2026-12-04",
            "titulo": "Oficial de vías públicas",
            "organismo": "Ayuntamiento de Alicante",
            "comunidad": "COMUNITAT VALENCIANA",
            "grupo_codigo": "C2",
            "plazas": 4,
            "cierre": "2027-01-07",
            "estado": "abierto",
        }
    ],
    "count": 1,
}


def test_table():
    text = views.render_payload(PAYLOAD, "table", color=False)
    assert "referencia" in text
    assert "1001" in text


def test_csv():
    text = views.render_payload(PAYLOAD, "csv")
    assert text.splitlines()[0].startswith("referencia,")
    assert "1001" in text


def test_text_detail():
    text = views.render_payload({"referencia": "1001", "titulo": "Prueba"}, "text")
    assert "Prueba" in text
    assert "Referencia" in text


def test_dashboard():
    state = SimpleNamespace(
        cache=SimpleNamespace(root="/tmp/cache"),
        index=SimpleNamespace(
            exists=True,
            count=lambda: 10,
            meta=lambda: {"last_sync_iso": "2026-12-04"},
        ),
        index_path="/tmp/cache/index.db",
    )
    text = views.dashboard(state)
    assert "oposiciones - convocatorias" in text
    assert "10" in text
