import os
import time
import uuid
from typing import Any

import psycopg
from fastapi import FastAPI, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from auth import router as auth_router
from replica_usuarios import router as replica_usuarios_router
from replica_comun import aplicar_fila

DSN = os.environ["DATABASE_URL"]
SERVIDOR = os.environ.get("SERVIDOR_ID", "edge")
MODO = os.environ.get("MODO", "auto")            # 'auto' | 'activo' | 'standby'
UMBRAL_S = int(os.environ.get("UMBRAL_S", "45"))  # sin latido del servidor fisico durante tanto tiempo -> AWS pasa a activo
LATIDO_TOKEN = os.environ["LATIDO_TOKEN"]  # opcional: si se define, el latido debe traerlo
ARRANQUE = time.time()
app = FastAPI(title="AgriSmart sync-api")
app.include_router(auth_router)   # usuarios, roles y sesiones (auth.py)
app.include_router(replica_usuarios_router)   # replicacion de usuarios con el servidor fisico (firmada)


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


# ---------- modo automatico: AWS toma el mando si el servidor fisico deja de dar latido ----------
def asegurar_tabla_latido(cur):
    cur.execute("CREATE TABLE IF NOT EXISTS public.sync_latido ("
                "servidor TEXT PRIMARY KEY, ultimo TIMESTAMPTZ NOT NULL DEFAULT now())")


def edad_latido() -> float | None:
    """Segundos desde el ultimo latido del servidor fisico (reloj de la BD), o None si nunca hubo."""
    with conectar() as con, con.cursor() as cur:
        asegurar_tabla_latido(cur)
        cur.execute("SELECT extract(epoch FROM (now() - ultimo)) AS edad FROM sync_latido WHERE servidor = 'edge'")
        fila = cur.fetchone()
    return float(fila["edad"]) if fila else None


def calcular_modo(configurado: str, edad: float | None, vivo_s: float, umbral: int = UMBRAL_S) -> str:
    """Modo efectivo. En 'auto', tras arrancar AWS espera `umbral` s antes de poder pasar a activo."""
    if configurado != "auto":
        return configurado
    sin_latido = vivo_s if edad is None else min(edad, vivo_s)
    return "activo" if sin_latido > umbral else "standby"


def estado_modo() -> dict:
    try:
        edad = edad_latido()
        bd = True
    except Exception:
        edad, bd = None, False
    vivo = time.time() - ARRANQUE
    return {"servidor": SERVIDOR, "configurado": MODO, "efectivo": calcular_modo(MODO, edad, vivo),
            "latido_hace_s": None if edad is None else round(edad, 1), "umbral_s": UMBRAL_S, "bd": bd}


class Latido(BaseModel):
    servidor: str = "edge"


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
    if estado_modo()["efectivo"] != "activo":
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


@app.post("/v1/sync/latido")
def latido(p: Latido, x_latido_token: str | None = Header(default=None)):
    if LATIDO_TOKEN and x_latido_token != LATIDO_TOKEN:
        raise HTTPException(401, "token invalido")
    with conectar() as con, con.cursor() as cur:
        asegurar_tabla_latido(cur)
        cur.execute("INSERT INTO sync_latido (servidor, ultimo) VALUES (%s, now()) "
                    "ON CONFLICT (servidor) DO UPDATE SET ultimo = now()", (p.servidor,))
    return {"ok": True}


@app.get("/v1/sync/modo")
def modo():
    return estado_modo()


class FilaNota(BaseModel):
    id: uuid.UUID
    celda_id: str | None = None
    texto: str
    autor: str
    version: int
    borrado: bool = False
    creado_en: str
    actualizado_en: str


class Replica(BaseModel):
    origen: str = "edge"
    filas: list[FilaNota]


@app.post("/v1/sync/replicar")
def replicar(p: Replica, x_latido_token: str | None = Header(default=None)):
    """Recibe notas del servidor fisico. Funciona en cualquier modo: replicar no es una escritura de la app."""
    if LATIDO_TOKEN and x_latido_token != LATIDO_TOKEN:
        raise HTTPException(401, "token invalido")
    resultados = []
    with conectar() as con, con.cursor() as cur:
        for f in p.filas:
            resultados.append({"id": str(f.id), "estado": aplicar_fila(cur, f.model_dump(mode="json"), p.origen)})
    return {"servidor": SERVIDOR, "resultados": resultados}
