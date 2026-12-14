"""Servicio de prueba de infraestructura (Fase 1).

No es el sistema AgriSmart: genera una carga conocida y repetible para comprobar que las
tres arquitecturas están bien configuradas y medir cómo responden.

  GET  /salud               estado del servicio
  GET  /cpu?iter=20000      trabajo de CPU fijo (cadena de SHA-256)
  GET  /memoria?mb=50       reserva y recorre N MB de memoria y la libera
  POST /eco                 devuelve el tamaño del cuerpo recibido (prueba de red)
  GET  /metrics             métricas Prometheus
"""

from __future__ import annotations

import hashlib
import os
import platform
import time

from fastapi import FastAPI, Query, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest, multiprocess

VERSION = "1.0.0"
ARQUITECTURA = os.getenv("ARQUITECTURA", "desconocida")
app = FastAPI(title="AgriSmart · Servicio de prueba de infraestructura", version=VERSION)

PETICIONES = Counter("banco_peticiones_total", "Peticiones atendidas", ["arquitectura", "ruta"])
DURACION = Histogram("banco_duracion_segundos", "Duración del trabajo", ["arquitectura", "ruta"],
                     buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5))


@app.get("/salud")
def salud():
    return {"estado": "ok", "version": VERSION, "arquitectura": ARQUITECTURA,
            "fase": "infraestructura", "nodo": platform.node()}


@app.get("/cpu")
def cpu(iter: int = Query(20000, ge=1, le=2_000_000)):
    inicio = time.perf_counter()
    h = b"agrismart"
    for _ in range(iter):
        h = hashlib.sha256(h).digest()
    s = time.perf_counter() - inicio
    PETICIONES.labels(ARQUITECTURA, "cpu").inc()
    DURACION.labels(ARQUITECTURA, "cpu").observe(s)
    return {"iteraciones": iter, "ms": round(s * 1000, 3), "resultado": h.hex()[:16]}


@app.get("/memoria")
def memoria(mb: int = Query(50, ge=1, le=1024)):
    inicio = time.perf_counter()
    bloque = bytearray(mb * 1024 * 1024)
    for i in range(0, len(bloque), 4096):
        bloque[i] = 1
    del bloque
    s = time.perf_counter() - inicio
    PETICIONES.labels(ARQUITECTURA, "memoria").inc()
    DURACION.labels(ARQUITECTURA, "memoria").observe(s)
    return {"mb": mb, "ms": round(s * 1000, 3)}


@app.post("/eco")
async def eco(peticion: Request):
    cuerpo = await peticion.body()
    PETICIONES.labels(ARQUITECTURA, "eco").inc()
    return {"bytes": len(cuerpo)}


@app.get("/metrics")
def metricas():
    if os.getenv("PROMETHEUS_MULTIPROC_DIR"):
        registro = CollectorRegistry()
        multiprocess.MultiProcessCollector(registro)
        return Response(generate_latest(registro), media_type=CONTENT_TYPE_LATEST)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
