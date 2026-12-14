"""Almacén local de lecturas (SQLite en modo WAL).

Se usa en las tres arquitecturas: en cloud vive en el disco de la instancia EC2,
en fog y en la híbrida vive en el servidor HP. La clave primaria (corrida, nodo, seq)
deduplica los reenvíos del buffer edge, de modo que la pérdida de datos se mide como
1 - (secuencias únicas recibidas / secuencias generadas).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS lecturas (
    corrida       TEXT    NOT NULL,
    nodo          TEXT    NOT NULL,
    seq           INTEGER NOT NULL,
    ts_origen_ms  INTEGER NOT NULL,
    ts_recepcion_ms INTEGER NOT NULL,
    valores       TEXT    NOT NULL,
    sincronizado  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (corrida, nodo, seq)
);
CREATE INDEX IF NOT EXISTS ix_pendientes ON lecturas (sincronizado, ts_recepcion_ms);
"""


def ahora_ms() -> int:
    return int(time.time() * 1000)


class Almacen:
    def __init__(self, ruta: str | Path):
        self.ruta = str(ruta)
        if self.ruta != ":memory:":
            Path(self.ruta).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(self.ruta, check_same_thread=False, isolation_level=None)
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.execute("PRAGMA synchronous=NORMAL")
        self._con.executescript(ESQUEMA)
        self._lock = threading.Lock()

    def insertar(self, lectura: dict, ts_recepcion_ms: int | None = None) -> bool:
        """Guarda una lectura. Devuelve False si era un duplicado."""
        fila = (
            str(lectura["corrida"]), str(lectura["nodo"]), int(lectura["seq"]),
            int(lectura["ts"]), ts_recepcion_ms or ahora_ms(),
            json.dumps(lectura.get("valores", {}), separators=(",", ":")),
        )
        with self._lock:
            cur = self._con.execute(
                "INSERT OR IGNORE INTO lecturas (corrida,nodo,seq,ts_origen_ms,ts_recepcion_ms,valores) "
                "VALUES (?,?,?,?,?,?)", fila)
            return cur.rowcount == 1

    def resumen_corrida(self, corrida: str) -> dict:
        with self._lock:
            filas = self._con.execute(
                "SELECT nodo, COUNT(*), MIN(seq), MAX(seq), MIN(ts_recepcion_ms), MAX(ts_recepcion_ms) "
                "FROM lecturas WHERE corrida=? GROUP BY nodo ORDER BY nodo", (corrida,)).fetchall()
        nodos = [{"nodo": f[0], "recibidas": f[1], "seq_min": f[2], "seq_max": f[3],
                  "primera_ms": f[4], "ultima_ms": f[5]} for f in filas]
        return {"corrida": corrida, "recibidas": sum(n["recibidas"] for n in nodos), "nodos": nodos}

    def exportar_corrida(self, corrida: str):
        with self._lock:
            return self._con.execute(
                "SELECT nodo, seq, ts_origen_ms, ts_recepcion_ms FROM lecturas WHERE corrida=? "
                "ORDER BY nodo, seq", (corrida,)).fetchall()

    # --- outbox para la sincronización fog → nube (solo arquitectura híbrida) ---
    def pendientes(self, limite: int = 500) -> list[tuple]:
        with self._lock:
            return self._con.execute(
                "SELECT corrida,nodo,seq,ts_origen_ms,ts_recepcion_ms,valores FROM lecturas "
                "WHERE sincronizado=0 ORDER BY ts_recepcion_ms LIMIT ?", (limite,)).fetchall()

    def marcar_sincronizadas(self, claves: list[tuple[str, str, int]]) -> None:
        with self._lock:
            self._con.execute("BEGIN")
            self._con.executemany(
                "UPDATE lecturas SET sincronizado=1 WHERE corrida=? AND nodo=? AND seq=?", claves)
            self._con.execute("COMMIT")

    def contar_pendientes(self) -> int:
        with self._lock:
            return self._con.execute("SELECT COUNT(*) FROM lecturas WHERE sincronizado=0").fetchone()[0]
