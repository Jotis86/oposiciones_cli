"""Índice SQLite de convocatorias y almacén local de favoritos/análisis.

El índice se reconstruye de forma atómica desde el XML del PAG. Los favoritos viven en una
base de datos aparte para que `cache clear` o una resincronización no los borren.
"""

from __future__ import annotations

import builtins
import json
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from . import config
from .niveles import Nivel, clausula_grupo, clausulas, exige_doctorado
from .normalize import norm, parse_date, plazo_estado, today
from .plazos import PLAZO_ESTIMADO

SCHEMA = """
CREATE TABLE IF NOT EXISTS convocatorias (
    referencia TEXT PRIMARY KEY,
    titulo TEXT,
    descripcion TEXT,
    organismo TEXT,
    organismo_norm TEXT,
    ambito TEXT,
    ambito_norm TEXT,
    comunidad TEXT,
    comunidad_norm TEXT,
    provincia TEXT,
    provincia_norm TEXT,
    grupo TEXT,
    grupo_codigo TEXT,
    nivel_titulacion TEXT,
    cuerpo TEXT,
    seleccion TEXT,
    seleccion_norm TEXT,
    via TEXT,
    via_norm TEXT,
    viagrupo TEXT,
    tipo TEXT,
    plazas_convocadas INTEGER,
    plazas_libres INTEGER,
    plazas_internas INTEGER,
    plazas_discapacidad_general INTEGER,
    plazas_discapacidad_intelectual INTEGER,
    fecha_publicacion TEXT,
    fecha_disposicion TEXT,
    diario TEXT,
    boe_id TEXT,
    url_pdf TEXT,
    url_info TEXT,
    url_pruebas TEXT,
    url_web TEXT,
    requisitos TEXT,
    observaciones TEXT,
    titulacion TEXT,
    unidad TEXT,
    codigogrupo TEXT,
    estado TEXT,
    cierre TEXT,
    dias_restantes INTEGER,
    search_text TEXT,
    disposiciones_json TEXT,
    raw_json TEXT,
    source_json TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS plazos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    referencia TEXT NOT NULL,
    plazo_id TEXT,
    inicio TEXT,
    fin TEXT,
    estado TEXT,
    dias_restantes INTEGER,
    mas_informacion TEXT
);

CREATE INDEX IF NOT EXISTS idx_conv_fecha ON convocatorias(fecha_publicacion);
CREATE INDEX IF NOT EXISTS idx_conv_comunidad ON convocatorias(comunidad_norm);
CREATE INDEX IF NOT EXISTS idx_conv_provincia ON convocatorias(provincia_norm);
CREATE INDEX IF NOT EXISTS idx_conv_grupo ON convocatorias(grupo_codigo);
CREATE INDEX IF NOT EXISTS idx_conv_estado ON convocatorias(estado);
CREATE INDEX IF NOT EXISTS idx_conv_cierre ON convocatorias(cierre);
CREATE INDEX IF NOT EXISTS idx_conv_organismo ON convocatorias(organismo_norm);
CREATE INDEX IF NOT EXISTS idx_plazos_ref ON plazos(referencia);
CREATE INDEX IF NOT EXISTS idx_plazos_fin ON plazos(fin);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

USER_SCHEMA = """
CREATE TABLE IF NOT EXISTS favoritos (
    referencia TEXT PRIMARY KEY,
    nota TEXT,
    tags TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS analisis (
    referencia TEXT PRIMARY KEY,
    payload_json TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS seguimientos (
    referencia TEXT PRIMARY KEY,
    boe_id TEXT NOT NULL,
    titulo TEXT,
    ambito TEXT,
    desde TEXT NOT NULL,
    revisado_hasta TEXT,
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS preferencias (
    clave TEXT PRIMARY KEY,
    valor TEXT
);
CREATE TABLE IF NOT EXISTS seguimiento_eventos (
    referencia TEXT NOT NULL,
    boe_id TEXT NOT NULL,
    fecha TEXT,
    payload_json TEXT,
    created_at TEXT,
    PRIMARY KEY (referencia, boe_id)
);
"""

# Regla única de "plazo abierto", la misma que ``normalize.plazo_estado``: tiene fin, el fin no
# ha pasado y, si tiene inicio, ya ha empezado. Recibe dos parámetros: hoy, hoy.
SQL_PLAZO_ABIERTO = "p.fin IS NOT NULL AND p.fin >= ? AND (p.inicio IS NULL OR p.inicio <= ?)"

# Próximo cierre real a fecha de hoy (un parámetro: hoy). El ``cierre`` guardado se calculó al
# construir el índice y puede haber pasado.
SQL_PROXIMO_CIERRE = (
    "(SELECT MIN(p.fin) FROM plazos p WHERE p.referencia = convocatorias.referencia "
    "AND p.fin >= ?)"
)

# El PAG clasifica por nivel de titulación y no distingue el grupo B, que queda dentro del
# nivel 3 (C1). Se filtra por C1 y se avisa.
GRUPO_EQUIVALENTE = {"B": "C1"}


def grupo_filtro(grupo: str | None) -> tuple[str | None, str | None]:
    """Devuelve (código que se filtra, aviso para el usuario o None)."""
    if not grupo:
        return None, None
    code = grupo.upper()
    equivalente = GRUPO_EQUIVALENTE.get(code)
    if equivalente:
        return equivalente, (
            f"el PAG no distingue el grupo {code}: se muestran las convocatorias de nivel "
            f"{equivalente}, que incluyen las del grupo {code} y las de {equivalente}"
        )
    return code, None


def grupos_filtro(grupo: str) -> list[str]:
    """Códigos que se buscan: el del PAG (B va dentro de C1) y el que dice el BOE."""
    return list(dict.fromkeys([grupo_filtro(grupo)[0] or "", grupo.upper()]))


# Plazas por turno en las consultas de plazos y calendario (alias c = convocatorias).
_PLAZAS_TURNO_SQL = (
    "c.plazas_libres, c.plazas_internas, "
    "(COALESCE(c.plazas_discapacidad_general, 0) "
    "+ COALESCE(c.plazas_discapacidad_intelectual, 0)) AS plazas_discapacidad"
)

SORT_COLUMNS = {
    "fecha": "fecha_publicacion DESC, referencia DESC",
    "fecha-asc": "fecha_publicacion ASC, referencia ASC",
    # Primero las que tienen un cierre hoy o después, ordenadas por ese cierre; después las
    # cerradas, de la más reciente a la más antigua. Usa SQL_PROXIMO_CIERRE (un parámetro).
    "cierre": (
        f"{SQL_PROXIMO_CIERRE} IS NULL, {SQL_PROXIMO_CIERRE} ASC, cierre DESC, referencia ASC"
    ),
    "plazas": "plazas_convocadas DESC, fecha_publicacion DESC",
    "titulo": "titulo ASC",
    "relevancia": "fecha_publicacion DESC, plazas_convocadas DESC",
}


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _row_to_record(row: sqlite3.Row, plazos: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    data = dict(row)
    data["plazas"] = {
        "convocadas": data.pop("plazas_convocadas", None),
        "libres": data.pop("plazas_libres", None),
        "internas": data.pop("plazas_internas", None),
        "discapacidad_general": data.pop("plazas_discapacidad_general", None),
        "discapacidad_intelectual": data.pop("plazas_discapacidad_intelectual", None),
    }
    data["enlaces"] = {
        "pdf": data.pop("url_pdf", None),
        "info": data.pop("url_info", None),
        "pruebas": data.pop("url_pruebas", None),
        "web": data.pop("url_web", None),
    }
    data["disposiciones"] = json.loads(data.pop("disposiciones_json", "[]") or "[]")
    data["raw"] = json.loads(data.pop("raw_json", "{}") or "{}")
    data["source"] = json.loads(data.pop("source_json", "{}") or "{}")
    data["plazos"] = plazos or []
    data.pop("search_text", None)
    data.pop("updated_at", None)
    return data


def _plazos_for(conn: sqlite3.Connection, referencia: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT plazo_id, inicio, fin, estado, dias_restantes, mas_informacion "
        "FROM plazos WHERE referencia = ? ORDER BY fin ASC, inicio ASC",
        (referencia,),
    ).fetchall()
    return [
        {
            "plazo_id": row["plazo_id"],
            "inicio": row["inicio"],
            "fin": row["fin"],
            "estado": row["estado"],
            "dias_restantes": row["dias_restantes"],
            "mas_informacion": row["mas_informacion"],
        }
        for row in rows
    ]


class Index:
    def __init__(self, path: Path) -> None:
        self.path = path.expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        # Usada por --mi-nivel: detectar en SQL plazas que exigen doctorado.
        conn.create_function("exige_doctorado", 1, exige_doctorado, deterministic=True)
        return conn

    def init(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    @property
    def exists(self) -> bool:
        return self.path.is_file() and self.path.stat().st_size > 0

    def meta(self) -> dict[str, str]:
        if not self.exists:
            return {}
        with self._connect() as conn:
            try:
                rows = conn.execute("SELECT key, value FROM meta").fetchall()
            except sqlite3.DatabaseError:
                return {}
        return {row["key"]: row["value"] for row in rows}

    def set_meta(self, key: str, value: str) -> None:
        """Guarda un dato de control que sobrevive a las reconstrucciones del índice."""
        self.init()
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value)
            )

    def boe_desde(self) -> str | None:
        """Fecha más antigua del BOE cubierta por el índice.

        Se guarda en ``meta`` al sincronizar; si falta (índices anteriores), se deduce de la
        ficha del BOE más antigua para no perder cobertura al actualizar.
        """
        value = self.meta().get("boe_desde")
        if value:
            return value
        if not self.exists:
            return None
        with self._connect() as conn:
            try:
                row = conn.execute(
                    "SELECT MIN(fecha_publicacion) FROM convocatorias "
                    "WHERE referencia LIKE 'BOE-%'"
                ).fetchone()
            except sqlite3.DatabaseError:
                return None
        return row[0] if row and row[0] else None

    def last_sync_ts(self) -> float:
        value = self.meta().get("last_sync_ts")
        try:
            return float(value) if value else 0.0
        except ValueError:
            return 0.0

    def is_fresh(self, ttl: float) -> bool:
        return self.exists and (time.time() - self.last_sync_ts()) <= ttl

    def count(self) -> int:
        if not self.exists:
            return 0
        with self._connect() as conn:
            try:
                return int(conn.execute("SELECT COUNT(*) FROM convocatorias").fetchone()[0])
            except sqlite3.DatabaseError:
                return 0

    def rebuild(self, records: list[dict[str, Any]], source: dict[str, Any]) -> int:
        if not records:
            raise ValueError("no hay registros para reconstruir el índice")
        self.init()
        now = _now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM plazos")
            conn.execute("DELETE FROM convocatorias")
            conn.executemany(
                """
                INSERT INTO convocatorias (
                    referencia, titulo, descripcion, organismo, organismo_norm, ambito,
                    ambito_norm, comunidad, comunidad_norm, provincia, provincia_norm, grupo,
                    grupo_codigo, nivel_titulacion, cuerpo, seleccion, seleccion_norm, via,
                    via_norm, viagrupo, tipo,
                    plazas_convocadas, plazas_libres, plazas_internas,
                    plazas_discapacidad_general, plazas_discapacidad_intelectual,
                    fecha_publicacion, fecha_disposicion, diario, boe_id,
                    url_pdf, url_info, url_pruebas, url_web, requisitos, observaciones,
                    titulacion, unidad, codigogrupo, estado, cierre, dias_restantes,
                    search_text, disposiciones_json, raw_json, source_json, updated_at
                ) VALUES (
                    :referencia, :titulo, :descripcion, :organismo, :organismo_norm, :ambito,
                    :ambito_norm, :comunidad, :comunidad_norm, :provincia, :provincia_norm,
                    :grupo, :grupo_codigo, :nivel_titulacion, :cuerpo, :seleccion,
                    :seleccion_norm, :via, :via_norm, :viagrupo, :tipo, :plazas_convocadas,
                    :plazas_libres, :plazas_internas,
                    :plazas_discapacidad_general, :plazas_discapacidad_intelectual,
                    :fecha_publicacion, :fecha_disposicion, :diario, :boe_id,
                    :url_pdf, :url_info, :url_pruebas, :url_web, :requisitos, :observaciones,
                    :titulacion, :unidad, :codigogrupo, :estado, :cierre, :dias_restantes,
                    :search_text, :disposiciones_json, :raw_json, :source_json, :updated_at
                )
                """,
                [self._row(record, now) for record in records],
            )
            plazo_rows: list[tuple[Any, ...]] = []
            for record in records:
                for plazo in record.get("plazos") or []:
                    plazo_rows.append(
                        (
                            record["referencia"],
                            plazo.get("plazo_id"),
                            plazo.get("inicio"),
                            plazo.get("fin"),
                            plazo.get("estado"),
                            plazo.get("dias_restantes"),
                            plazo.get("mas_informacion"),
                        )
                    )
            conn.executemany(
                "INSERT INTO plazos (referencia, plazo_id, inicio, fin, estado, "
                "dias_restantes, mas_informacion) VALUES (?, ?, ?, ?, ?, ?, ?)",
                plazo_rows,
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                ("last_sync_ts", str(time.time())),
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                ("last_sync_iso", now),
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                ("count", str(len(records))),
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                ("source", json.dumps(source, ensure_ascii=False)),
            )
            conn.commit()
        return len(records)

    @staticmethod
    def _row(record: dict[str, Any], now: str) -> dict[str, Any]:
        plazas = record.get("plazas") or {}
        return {
            "referencia": record["referencia"],
            "titulo": record.get("titulo"),
            "descripcion": record.get("descripcion"),
            "organismo": record.get("organismo"),
            "organismo_norm": norm(record.get("organismo")),
            "ambito": record.get("ambito"),
            "ambito_norm": norm(record.get("ambito")),
            "comunidad": record.get("comunidad"),
            "comunidad_norm": norm(record.get("comunidad")),
            "provincia": record.get("provincia"),
            "provincia_norm": norm(record.get("provincia")),
            "grupo": record.get("grupo"),
            "grupo_codigo": record.get("grupo_codigo"),
            "nivel_titulacion": record.get("nivel_titulacion"),
            "cuerpo": record.get("cuerpo"),
            "seleccion": record.get("seleccion"),
            "seleccion_norm": norm(record.get("seleccion")),
            "via": record.get("via"),
            "via_norm": norm(record.get("via")),
            "viagrupo": record.get("viagrupo"),
            "tipo": record.get("tipo"),
            "plazas_convocadas": plazas.get("convocadas"),
            "plazas_libres": plazas.get("libres"),
            "plazas_internas": plazas.get("internas"),
            "plazas_discapacidad_general": plazas.get("discapacidad_general"),
            "plazas_discapacidad_intelectual": plazas.get("discapacidad_intelectual"),
            "fecha_publicacion": record.get("fecha_publicacion"),
            "fecha_disposicion": record.get("fecha_disposicion"),
            "diario": record.get("diario"),
            "boe_id": record.get("boe_id"),
            "url_pdf": (record.get("enlaces") or {}).get("pdf"),
            "url_info": (record.get("enlaces") or {}).get("info"),
            "url_pruebas": (record.get("enlaces") or {}).get("pruebas"),
            "url_web": (record.get("enlaces") or {}).get("web"),
            "requisitos": record.get("requisitos"),
            "observaciones": record.get("observaciones"),
            "titulacion": record.get("titulacion"),
            "unidad": record.get("unidad"),
            "codigogrupo": record.get("codigogrupo"),
            "estado": record.get("estado"),
            "cierre": record.get("cierre"),
            "dias_restantes": record.get("dias_restantes"),
            "search_text": record.get("search_text"),
            "disposiciones_json": json.dumps(
                record.get("disposiciones") or [], ensure_ascii=False
            ),
            "raw_json": json.dumps(record.get("raw") or {}, ensure_ascii=False),
            "source_json": json.dumps(record.get("source") or {}, ensure_ascii=False),
            "updated_at": now,
        }

    # ------------------------------------------------------------------ reads

    def get(self, referencia: str) -> dict[str, Any] | None:
        if not self.exists:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM convocatorias WHERE referencia = ?", (str(referencia),)
            ).fetchone()
            if row is None:
                return None
            return refresh_states(_row_to_record(row, _plazos_for(conn, str(referencia))))

    def get_by_boe(self, boe_id: str) -> dict[str, Any] | None:
        if not self.exists:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM convocatorias WHERE boe_id = ? LIMIT 1", (boe_id,)
            ).fetchone()
            if row is None:
                return None
            return refresh_states(_row_to_record(row, _plazos_for(conn, row["referencia"])))

    def _where(
        self,
        *,
        texto: str | None = None,
        grupo: str | None = None,
        provincia: str | None = None,
        comunidad: str | None = None,
        organismo: str | None = None,
        especialidad: str | None = None,
        ambito: str | None = None,
        tipo_personal: str | None = None,
        via: str | None = None,
        abiertas: bool = False,
        desde: str | None = None,
        hasta: str | None = None,
        plazas_min: int | None = None,
        plazas_max: int | None = None,
        tipo: str = "convocatoria",
        include_future: bool = False,
        include_unknown_deadline: bool = False,
        mi_nivel: Nivel | None = None,
        turno: str | None = None,
        vigentes: bool = False,
        sin_grupo: bool = False,
        base: date | None = None,
    ) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        ref = base or today()

        if tipo == "convocatoria":
            clauses.append("tipo = 'CONVOCATORIA'")
        elif tipo == "bolsa":
            clauses.append("tipo = 'BOLSA'")

        if not include_future:
            clauses.append("(fecha_publicacion IS NULL OR fecha_publicacion <= ?)")
            params.append(ref.isoformat())

        for token in norm(texto).split():
            clauses.append("search_text LIKE ?")
            params.append(f"%{token}%")

        if especialidad:
            for token in norm(especialidad).split():
                clauses.append("search_text LIKE ?")
                params.append(f"%{token}%")

        if grupo:
            clause, grupo_params = clausula_grupo(grupos_filtro(grupo), "", sin_grupo)
            clauses.append(clause)
            params.extend(grupo_params)

        if organismo:
            clauses.append("organismo_norm LIKE ?")
            params.append(f"%{norm(organismo)}%")

        if provincia:
            token = norm(provincia)
            clauses.append("(provincia_norm LIKE ? OR comunidad_norm LIKE ?)")
            params.extend([f"%{token}%", f"%{token}%"])

        if comunidad:
            clauses.append("comunidad_norm LIKE ?")
            params.append(f"%{norm(comunidad)}%")

        if ambito:
            clauses.append("ambito_norm LIKE ?")
            params.append(f"%{norm(ambito)}%")

        if tipo_personal:
            clauses.append("seleccion_norm LIKE ?")
            params.append(f"%{norm(tipo_personal)}%")

        if via:
            clauses.append("via_norm LIKE ?")
            params.append(f"%{norm(via)}%")

        if desde:
            clauses.append("fecha_publicacion >= ?")
            params.append(desde)

        if hasta:
            clauses.append("fecha_publicacion <= ?")
            params.append(hasta)

        if plazas_min is not None:
            clauses.append("COALESCE(plazas_convocadas, 0) >= ?")
            params.append(plazas_min)

        if plazas_max is not None:
            clauses.append("COALESCE(plazas_convocadas, 0) <= ?")
            params.append(plazas_max)

        if abiertas:
            clauses.append(
                "EXISTS (SELECT 1 FROM plazos p WHERE p.referencia = convocatorias.referencia "
                f"AND {SQL_PLAZO_ABIERTO})"
            )
            params.extend([ref.isoformat(), ref.isoformat()])

        extra_clauses, extra_params = clausulas(mi_nivel, turno, sin_grupo=sin_grupo)
        clauses.extend(extra_clauses)
        params.extend(extra_params)

        if vigentes:
            # Vigente: algún plazo no ha terminado (abierto o por abrir) o, si no se conoce
            # ningún fin, publicada hace poco. Lo cerrado y lo antiguo, con --historico.
            clauses.append(
                "(EXISTS (SELECT 1 FROM plazos p WHERE p.referencia = convocatorias.referencia "
                "AND p.fin IS NOT NULL AND p.fin >= ?) OR (NOT EXISTS (SELECT 1 FROM plazos p "
                "WHERE p.referencia = convocatorias.referencia AND p.fin IS NOT NULL) "
                "AND fecha_publicacion >= ?))"
            )
            params.extend([
                ref.isoformat(),
                (ref - timedelta(days=config.DIAS_VIGENCIA_SIN_PLAZO)).isoformat(),
            ])

        if include_unknown_deadline:
            clauses.append(
                "NOT EXISTS (SELECT 1 FROM plazos p WHERE p.referencia = convocatorias.referencia)"
            )

        sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        return sql, params

    def search(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        sort: str = "relevancia",
        **filters: Any,
    ) -> tuple[list[dict[str, Any]], int]:
        if not self.exists:
            return [], 0
        ref = filters.get("base") or today()
        where, params = self._where(**filters)
        order = SORT_COLUMNS.get(sort, SORT_COLUMNS["relevancia"])
        order_params = [ref.isoformat()] * order.count("?")
        with self._connect() as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM convocatorias{where}", params
                ).fetchone()[0]
            )
            rows = conn.execute(
                f"SELECT * FROM convocatorias{where} ORDER BY {order} LIMIT ? OFFSET ?",
                [*params, *order_params, limit, offset],
            ).fetchall()
            # estado, cierre y dias_restantes se guardaron al construir el índice: se
            # recalculan con la fecha de hoy a partir de los plazos.
            return [
                refresh_states(_row_to_record(row, _plazos_for(conn, row["referencia"])), ref)
                for row in rows
            ], total

    def records(self, **filters: Any) -> list[dict[str, Any]]:
        """Todas las fichas que cumplen los filtros, ordenadas por referencia.

        Para exportaciones: carga los plazos en una sola consulta en vez de una por ficha.
        """
        if not self.exists:
            return []
        ref = filters.get("base") or today()
        where, params = self._where(**filters)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM convocatorias{where} ORDER BY referencia ASC", params
            ).fetchall()
            plazos: dict[str, list[dict[str, Any]]] = {}
            for row in conn.execute(
                "SELECT referencia, plazo_id, inicio, fin, estado, dias_restantes, "
                "mas_informacion FROM plazos ORDER BY fin ASC, inicio ASC"
            ):
                item = dict(row)
                plazos.setdefault(item.pop("referencia"), []).append(item)
        return [
            refresh_states(_row_to_record(row, plazos.get(row["referencia"])), ref)
            for row in rows
        ]

    def plazos(
        self,
        *,
        dias: int = 30,
        solo_abiertos: bool = True,
        incluir_proximos: bool = False,
        comunidad: str | None = None,
        provincia: str | None = None,
        grupo: str | None = None,
        tipo: str = "convocatoria",
        limit: int = 50,
        mi_nivel: Nivel | None = None,
        turno: str | None = None,
        sin_grupo: bool = False,
        base: date | None = None,
    ) -> list[dict[str, Any]]:
        if not self.exists:
            return []
        ref = base or today()
        until = ref + timedelta(days=max(0, dias))
        clauses = ["p.fin IS NOT NULL", "p.fin >= ?", "p.fin <= ?"]
        params: list[Any] = [ref.isoformat(), until.isoformat()]
        if solo_abiertos:
            clauses.append(f"({SQL_PLAZO_ABIERTO})")
            params.extend([ref.isoformat(), ref.isoformat()])
        elif incluir_proximos:
            clauses.append("p.inicio IS NOT NULL AND p.inicio > ?")
            params.append(ref.isoformat())
        if tipo == "convocatoria":
            clauses.append("c.tipo = 'CONVOCATORIA'")
        elif tipo == "bolsa":
            clauses.append("c.tipo = 'BOLSA'")
        if comunidad:
            clauses.append("c.comunidad_norm LIKE ?")
            params.append(f"%{norm(comunidad)}%")
        if provincia:
            token = norm(provincia)
            clauses.append("(c.provincia_norm LIKE ? OR c.comunidad_norm LIKE ?)")
            params.extend([f"%{token}%", f"%{token}%"])
        if grupo:
            clause, grupo_params = clausula_grupo(grupos_filtro(grupo), "c.", sin_grupo)
            clauses.append(clause)
            params.extend(grupo_params)
        extra_clauses, extra_params = clausulas(mi_nivel, turno, prefix="c.", sin_grupo=sin_grupo)
        clauses.extend(extra_clauses)
        params.extend(extra_params)
        where = " WHERE " + " AND ".join(clauses)
        sql = (
            "SELECT c.referencia, c.titulo, c.organismo, c.comunidad, c.provincia, "
            "c.grupo_codigo, c.plazas_convocadas AS plazas, " + _PLAZAS_TURNO_SQL + ", "
            "p.inicio, p.fin, p.plazo_id "
            "FROM plazos p JOIN convocatorias c ON c.referencia = p.referencia"
            f"{where} ORDER BY p.fin ASC, c.referencia ASC LIMIT ?"
        )
        with self._connect() as conn:
            rows = conn.execute(sql, [*params, limit]).fetchall()
        return [_with_plazo_state(dict(row), ref) for row in rows]

    def calendar(
        self,
        *,
        dias: int = 90,
        comunidad: str | None = None,
        grupo: str | None = None,
        tipo: str = "convocatoria",
        base: date | None = None,
        limit: int = 500,
        mi_nivel: Nivel | None = None,
        turno: str | None = None,
        sin_grupo: bool = False,
    ) -> list[dict[str, Any]]:
        if not self.exists:
            return []
        ref = base or today()
        until = ref + timedelta(days=max(0, dias))
        clauses = ["p.fin IS NOT NULL", "p.fin >= ?", "p.fin <= ?"]
        params: list[Any] = [ref.isoformat(), until.isoformat()]
        if tipo == "convocatoria":
            clauses.append("c.tipo = 'CONVOCATORIA'")
        elif tipo == "bolsa":
            clauses.append("c.tipo = 'BOLSA'")
        if comunidad:
            clauses.append("c.comunidad_norm LIKE ?")
            params.append(f"%{norm(comunidad)}%")
        if grupo:
            clause, grupo_params = clausula_grupo(grupos_filtro(grupo), "c.", sin_grupo)
            clauses.append(clause)
            params.extend(grupo_params)
        extra_clauses, extra_params = clausulas(mi_nivel, turno, prefix="c.", sin_grupo=sin_grupo)
        clauses.extend(extra_clauses)
        params.extend(extra_params)
        where = " WHERE " + " AND ".join(clauses)
        sql = (
            "SELECT c.referencia, c.titulo, c.organismo, c.comunidad, c.provincia, "
            "c.grupo_codigo, c.plazas_convocadas AS plazas, " + _PLAZAS_TURNO_SQL + ", "
            "p.inicio, p.fin, p.plazo_id "
            "FROM plazos p JOIN convocatorias c ON c.referencia = p.referencia"
            f"{where} ORDER BY p.fin ASC, c.referencia ASC LIMIT ?"
        )
        with self._connect() as conn:
            rows = conn.execute(sql, [*params, limit]).fetchall()
        return [_with_plazo_state(dict(row), ref) for row in rows]

    def stats(
        self,
        *,
        por: str = "comunidad",
        desde: str | None = None,
        hasta: str | None = None,
        abiertas: bool = False,
        tipo: str = "convocatoria",
        top: int = 15,
        base: date | None = None,
    ) -> dict[str, Any]:
        if not self.exists:
            return {"totales": {}, "filas": []}
        expression = config.STATS_FIELDS.get(por, config.STATS_FIELDS["comunidad"])
        where, params = self._where(
            desde=desde,
            hasta=hasta,
            abiertas=abiertas,
            tipo=tipo,
            base=base,
        )
        where_open, params_open = self._where(
            desde=desde,
            hasta=hasta,
            abiertas=False,
            tipo=tipo,
            base=base,
        )
        connector = " AND " if where_open else " WHERE "
        with self._connect() as conn:
            totals = conn.execute(
                f"SELECT COUNT(*) AS convocatorias, "
                f"COALESCE(SUM(plazas_convocadas), 0) AS plazas "
                f"FROM convocatorias{where}",
                params,
            ).fetchone()
            open_total = conn.execute(
                f"SELECT COUNT(*) FROM convocatorias{where_open}{connector}"
                f"EXISTS (SELECT 1 FROM plazos p WHERE p.referencia = convocatorias.referencia "
                f"AND {SQL_PLAZO_ABIERTO})",
                [*params_open, (base or today()).isoformat(), (base or today()).isoformat()],
            ).fetchone()[0]
            order = "clave ASC" if por == "mes" else "convocatorias DESC, plazas DESC"
            rows = conn.execute(
                f"SELECT {expression} AS clave, COUNT(*) AS convocatorias, "
                f"COALESCE(SUM(plazas_convocadas), 0) AS plazas "
                f"FROM convocatorias{where} GROUP BY clave "
                f"ORDER BY {order} LIMIT ?",
                [*params, top],
            ).fetchall()
        return {
            "totales": {
                "convocatorias": int(totals["convocatorias"] or 0),
                "plazas": int(totals["plazas"] or 0),
                "abiertas": int(open_total or 0),
            },
            "filas": [dict(row) for row in rows],
        }

    def audit(self) -> dict[str, dict[str, Any]]:
        """Porcentaje de campos vacíos por columna, para detectar cambios de esquema."""
        if not self.exists:
            return {}
        columns = (
            "titulo",
            "organismo",
            "comunidad",
            "provincia",
            "grupo_codigo",
            "fecha_publicacion",
            "cierre",
            "plazas_convocadas",
            "requisitos",
            "boe_id",
        )
        with self._connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM convocatorias").fetchone()[0])
            if total == 0:
                return {}
            result: dict[str, dict[str, Any]] = {}
            for column in columns:
                empty = int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM convocatorias "
                        f"WHERE {column} IS NULL OR TRIM(CAST({column} AS TEXT)) = ''"
                    ).fetchone()[0]
                )
                result[column] = {
                    "vacios": empty,
                    "porcentaje": round(empty * 100 / total, 1),
                }
        return result

    def all_refs(self) -> list[str]:
        if not self.exists:
            return []
        with self._connect() as conn:
            return [row[0] for row in conn.execute("SELECT referencia FROM convocatorias")]


class UserStore:
    def __init__(self, path: Path) -> None:
        self.path = path.expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as conn:
            conn.executescript(USER_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def add(self, referencia: str, nota: str | None = None, tags: str | None = None) -> None:
        now = _now_iso()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO favoritos (referencia, nota, tags, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(referencia) DO UPDATE SET nota = excluded.nota, "
                "tags = excluded.tags, updated_at = excluded.updated_at",
                (referencia, nota, tags, now, now),
            )

    def remove(self, referencia: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM favoritos WHERE referencia = ?", (referencia,))
            return cursor.rowcount > 0

    def clear(self) -> int:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM favoritos")
            return cursor.rowcount

    def list(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT referencia, nota, tags, created_at, updated_at FROM favoritos "
                "ORDER BY created_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def get(self, referencia: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT referencia, nota, tags, created_at, updated_at FROM favoritos "
                "WHERE referencia = ?",
                (referencia,),
            ).fetchone()
        return dict(row) if row else None

    def save_analysis(self, referencia: str, payload: dict[str, Any]) -> None:
        now = _now_iso()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO analisis (referencia, payload_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(referencia) DO UPDATE SET payload_json = excluded.payload_json, "
                "updated_at = excluded.updated_at",
                (referencia, json.dumps(payload, ensure_ascii=False), now, now),
            )

    def get_analysis(self, referencia: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM analisis WHERE referencia = ?", (referencia,)
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["payload_json"])

    # ------------------------------------------------------------- preferencias

    def preferences(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT clave, valor FROM preferencias").fetchall()
        return {row["clave"]: row["valor"] for row in rows if row["valor"]}

    def set_preferences(self, values: dict[str, str | None]) -> None:
        with self._connect() as conn:
            for clave, valor in values.items():
                if valor:
                    conn.execute(
                        "INSERT INTO preferencias (clave, valor) VALUES (?, ?) "
                        "ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
                        (clave, valor),
                    )
                else:
                    conn.execute("DELETE FROM preferencias WHERE clave = ?", (clave,))

    # ------------------------------------------------------------- seguimientos

    def follow(
        self, referencia: str, boe_id: str, titulo: str | None, ambito: str | None, desde: str
    ) -> bool:
        """Empieza a seguir una convocatoria. Devuelve False si ya se seguía."""
        now = _now_iso()
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO seguimientos (referencia, boe_id, titulo, ambito, desde, "
                "revisado_hasta, created_at, updated_at) VALUES (?, ?, ?, ?, ?, NULL, ?, ?)",
                (referencia, boe_id, titulo, ambito, desde, now, now),
            )
            return cursor.rowcount > 0

    def unfollow(self, referencia: str) -> bool:
        with self._connect() as conn:
            conn.execute("DELETE FROM seguimiento_eventos WHERE referencia = ?", (referencia,))
            cursor = conn.execute("DELETE FROM seguimientos WHERE referencia = ?", (referencia,))
            return cursor.rowcount > 0

    def follows(self) -> builtins.list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT s.*, COUNT(e.boe_id) AS eventos, MAX(e.fecha) AS ultimo_evento "
                "FROM seguimientos s LEFT JOIN seguimiento_eventos e "
                "ON e.referencia = s.referencia GROUP BY s.referencia ORDER BY s.created_at"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_follow(self, referencia: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM seguimientos WHERE referencia = ?", (referencia,)
            ).fetchone()
        return dict(row) if row else None

    def set_reviewed(self, referencia: str, hasta: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE seguimientos SET revisado_hasta = ?, updated_at = ? WHERE referencia = ?",
                (hasta, _now_iso(), referencia),
            )

    def add_events(self, referencia: str, eventos: builtins.list[dict[str, Any]]) -> builtins.list[dict[str, Any]]:
        """Guarda los anuncios encontrados y devuelve los que no se conocían."""
        nuevos = []
        now = _now_iso()
        with self._connect() as conn:
            for evento in eventos:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO seguimiento_eventos (referencia, boe_id, fecha, "
                    "payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
                    (referencia, evento["boe_id"], evento.get("fecha"),
                     json.dumps(evento, ensure_ascii=False), now),
                )
                if cursor.rowcount > 0:
                    nuevos.append(evento)
        return nuevos

    def events(self, referencia: str) -> builtins.list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM seguimiento_eventos WHERE referencia = ? "
                "ORDER BY fecha, boe_id",
                (referencia,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]


def _with_plazo_state(row: dict[str, Any], ref: date) -> dict[str, Any]:
    """Estado y días restantes de un plazo, calculados con la fecha de consulta."""
    inicio = parse_date(row.get("inicio"))
    fin = parse_date(row.get("fin"))
    row["estado"] = plazo_estado(inicio, fin, ref)
    row["dias_restantes"] = (fin - ref).days if fin else None
    row["fuente"] = "BOE" if str(row.get("referencia") or "").startswith("BOE-") else "PAG"
    row["cierre_estimado"] = row.get("plazo_id") == PLAZO_ESTIMADO
    return row


def grupo_origen(record: dict[str, Any]) -> str | None:
    """De dónde sale el grupo: ``PAG`` (declarado), ``anuncio`` (lo dice el texto del BOE),
    ``subescala`` (deducido de la subescala que cita el anuncio), ``promocion`` (deducido del grupo
    que se exige para la promoción interna), ``ley`` (lo fija la ley autonómica: Policía Local y
    bomberos), ``tasa`` (deducido de la tasa de examen del Estado) o ``None`` si no se sabe."""
    raw = record.get("raw") or {}
    if raw.get("grupo_origen"):
        return str(raw["grupo_origen"])
    if not record.get("grupo_codigo"):
        return None
    return "BOE" if str(record.get("referencia") or "").startswith("BOE-") else "PAG"


def _marcar_origen(record: dict[str, Any]) -> dict[str, Any]:
    """Añade de dónde viene la ficha y si su cierre es una estimación del BOE."""
    record["fuente"] = "BOE" if str(record.get("referencia") or "").startswith("BOE-") else "PAG"
    record["grupo_origen"] = grupo_origen(record)
    raw = record.get("raw") or {}
    if raw.get("grupos") and (len(raw["grupos"]) > 1 or raw.get("grupo_incompleto")):
        record["grupos"] = raw["grupos"]
    if raw.get("grupo_incompleto"):
        record["grupo_incompleto"] = True
    if raw.get("laboral"):
        record["laboral"] = True
    if raw.get("servicios"):
        record["servicios"] = raw["servicios"]
    if raw.get("reapertura") or raw.get("plazo_reabierto"):
        record["plazo_reabierto"] = True
    record["cierre_estimado"] = any(
        plazo.get("plazo_id") == PLAZO_ESTIMADO and plazo.get("fin") == record.get("cierre")
        for plazo in record.get("plazos") or []
    )
    return record


def refresh_states(record: dict[str, Any], base: date | None = None) -> dict[str, Any]:
    """Recalcula estados y días restantes con la fecha actual."""
    ref = base or today()
    plazos = record.get("plazos") or []
    for plazo in plazos:
        inicio = parse_date(plazo.get("inicio"))
        fin = parse_date(plazo.get("fin"))
        plazo["estado"] = plazo_estado(inicio, fin, ref)
        plazo["dias_restantes"] = (fin - ref).days if fin else None
    record["plazos"] = plazos
    if not plazos:
        record["estado"] = "desconocido"
        record["cierre"] = None
        record["dias_restantes"] = None
        return _marcar_origen(record)
    states = {plazo["estado"] for plazo in plazos}
    for candidate in ("abierto", "proximo", "cerrado"):
        if candidate in states:
            record["estado"] = candidate
            break
    else:
        record["estado"] = "desconocido"
    future = [p for p in plazos if p.get("fin") and (parse_date(p["fin"]) or ref) >= ref]
    if future:
        selected = min(future, key=lambda p: p["fin"])
        record["cierre"] = selected["fin"]
        record["dias_restantes"] = selected.get("dias_restantes")
    else:
        selected = max((p for p in plazos if p.get("fin")), key=lambda p: p["fin"], default=None)
        record["cierre"] = selected["fin"] if selected else None
        record["dias_restantes"] = selected.get("dias_restantes") if selected else None
    return _marcar_origen(record)
