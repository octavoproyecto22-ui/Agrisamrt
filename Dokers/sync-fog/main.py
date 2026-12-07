import os
import uuid
from typing import Any

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel

DSN = os.environ["DATABASE_URL"]
SERVIDOR = os.environ.get("SERVIDOR_ID", "edge")
MODO = os.environ.get("MODO", "activo")          # 'activo' | 'standby'
app = FastAPI(title="AgriSmart sync-api")
from auth import router as auth_router
app.include_router(auth_router)


class Cambio(BaseModel):
    op_id: uuid.UUID
    tabla: str
    id: uuid.UUID
    op: str                       # 'upsert' | 'delete'
    base_version: int = 0
    datos: dict[str, Any] = {}


class Push(BaseModel):
    device_id: str
    cambios: list[Cambio]


def conectar():
    return psycopg.connect(DSN, row_factory=dict_row)


def aplicar(cur, dev: str, c: Cambio) -> dict:
    base = {"op_id": c.op_id}
    if c.tabla != "notas_campo":
        return {**base, "estado": "error", "detalle": "tabla no sincronizable"}
    cur.execute("SELECT * FROM notas_campo WHERE id = %s FOR UPDATE", (c.id,))
    fila = cur.fetchone()
    if fila is None:
        if c.op == "delete":
            return {**base, "estado": "aplicado", "version": 0}
        cur.execute(
            "INSERT INTO notas_campo (id, celda_id, texto, autor) VALUES (%s, %s, %s, %s)",
            (c.id, c.datos.get("celda_id"), c.datos.get("texto", ""), dev))
        return {**base, "estado": "aplicado", "version": 1}
    if c.base_version != fila["version"]:
        cur.execute(
            "INSERT INTO sync_conflictos (op_id, fila_id, device_id, datos_cliente, version_servidor) "
            "VALUES (%s, %s, %s, %s, %s)",
            (c.op_id, c.id, dev, Jsonb(c.datos), fila["version"]))
        return {**base, "estado": "conflicto", "version": fila["version"], "servidor": fila}
    if c.op == "delete":
        cur.execute("UPDATE notas_campo SET borrado = true, version = version + 1, "
                    "actualizado_en = now() WHERE id = %s RETURNING version", (c.id,))
    else:
        cur.execute("UPDATE notas_campo SET texto = %s, celda_id = %s, version = version + 1, "
                    "actualizado_en = now() WHERE id = %s RETURNING version",
                    (c.datos.get("texto", ""), c.datos.get("celda_id"), c.id))
    return {**base, "estado": "aplicado", "version": cur.fetchone()["version"]}


@app.post("/v1/sync/push")
def push(p: Push):
    if MODO != "activo":
        raise HTTPException(503, "standby", headers={"Retry-After": "30"})
    resultados = []
    with conectar() as con, con.cursor() as cur:        # el lote entero es una transaccion
        for c in p.cambios:
            cur.execute("SELECT resultado FROM sync_ops WHERE op_id = %s", (c.op_id,))
            previo = cur.fetchone()
            if previo:                                  # reintento de algo ya aplicado
                r = previo["resultado"]
                resultados.append({**r, "estado": "duplicado" if r["estado"] == "aplicado" else r["estado"]})
                continue
            r = jsonable_encoder(aplicar(cur, p.device_id, c))
            cur.execute("INSERT INTO sync_ops (op_id, device_id, resultado) VALUES (%s, %s, %s)",
                        (c.op_id, p.device_id, Jsonb(r)))
            resultados.append(r)
    return {"servidor": SERVIDOR, "resultados": resultados}


@app.get("/v1/sync/pull")
def pull(ts: str = "1970-01-01T00:00:00+00:00", id: uuid.UUID = uuid.UUID(int=0), limite: int = 500):
    limite = min(limite, 1000)
    with conectar() as con, con.cursor() as cur:
        cur.execute("SELECT * FROM notas_campo WHERE (sync_ts, id) > (%s::timestamptz, %s) "
                    "ORDER BY sync_ts, id LIMIT %s", (ts, id, limite))
        filas = cur.fetchall()
    cursor = {"ts": filas[-1]["sync_ts"], "id": filas[-1]["id"]} if filas else None
    return jsonable_encoder({"servidor": SERVIDOR, "cambios": filas, "cursor": cursor,
                             "hay_mas": len(filas) == limite})


@app.get("/v1/sync/lecturas")
def lecturas(horas: int = 48, nodo_id: str | None = None, limite: int = 5000):
    with conectar() as con, con.cursor() as cur:
        cur.execute("SELECT nodo_id, secuencia, medido_en, humedad_suelo, temperatura_suelo, "
                    "temperatura_aire, humedad_aire, bateria_v FROM lecturas "
                    "WHERE medido_en > now() - make_interval(hours => %s) "
                    "AND (%s::text IS NULL OR nodo_id = %s) ORDER BY medido_en DESC LIMIT %s",
                    (horas, nodo_id, nodo_id, min(limite, 20000)))
        return jsonable_encoder({"servidor": SERVIDOR, "lecturas": cur.fetchall()})


@app.get("/v1/sync/celdas")
def celdas():
    with conectar() as con, con.cursor() as cur:
        cur.execute("SELECT id, ST_Y(geom) AS lat, ST_X(geom) AS lon, ph, nitrogeno, carbono_organico, "
                    "arcilla, arena, limo, fosforo, potasio FROM celdas ORDER BY id")
        return jsonable_encoder({"servidor": SERVIDOR, "celdas": cur.fetchall()})
