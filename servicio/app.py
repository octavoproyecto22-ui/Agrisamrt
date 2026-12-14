"""API HTTP del servicio de delimitación (idéntica en cloud, fog e híbrida).

La variable de entorno ARQUITECTURA solo etiqueta las métricas y las respuestas;
no cambia el cálculo.
"""

from __future__ import annotations

import os
import platform
import time
import uuid

import numpy as np
from fastapi import FastAPI, HTTPException, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest, multiprocess
from pydantic import BaseModel, Field, model_validator

from zonas import VERSION_SERVICIO, delimitar

ARQUITECTURA = os.getenv("ARQUITECTURA", "desconocida")
NODO = os.getenv("NODO", platform.node())

app = FastAPI(title="AgriSmart · Servicio de delimitación de zonas de manejo", version=VERSION_SERVICIO)

TRABAJOS = Counter("zonas_trabajos_total", "Trabajos de delimitación", ["arquitectura", "resultado"])
DURACION = Histogram(
    "zonas_trabajo_segundos",
    "Duración del cálculo de delimitación",
    ["arquitectura", "tamano"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 16, 32),
)


class Celda(BaseModel):
    id: str
    x: float
    y: float
    valores: dict[str, float]


class SolicitudDelimitacion(BaseModel):
    parcela_id: str = "parcela"
    variables: list[str] = Field(min_length=1)
    k: int = Field(default=3, ge=1, le=10)
    semilla: int = 42
    tolerancia: float = Field(default=0.2, ge=0, lt=1)
    calcular_silueta: bool = True
    celdas: list[Celda] = Field(min_length=2, max_length=20000)

    @model_validator(mode="after")
    def _variables_presentes(self):
        faltan = {v for c in self.celdas for v in self.variables if v not in c.valores}
        if faltan:
            raise ValueError(f"Variables ausentes en algunas celdas: {sorted(faltan)}")
        return self


def _tramo(n: int) -> str:
    return "<=300" if n <= 300 else "<=1000" if n <= 1000 else ">1000"


@app.get("/salud")
def salud():
    return {"estado": "ok", "version": VERSION_SERVICIO, "arquitectura": ARQUITECTURA, "nodo": NODO}


@app.post("/trabajos")
def crear_trabajo(sol: SolicitudDelimitacion):
    X = np.array([[c.valores[v] for v in sol.variables] for c in sol.celdas], dtype=np.float64)
    inicio = time.perf_counter()
    try:
        r = delimitar(X, k=sol.k, semilla=sol.semilla, tolerancia=sol.tolerancia,
                      calcular_silueta=sol.calcular_silueta)
    except ValueError as e:
        TRABAJOS.labels(ARQUITECTURA, "error").inc()
        raise HTTPException(status_code=422, detail=str(e)) from e
    segundos = time.perf_counter() - inicio
    DURACION.labels(ARQUITECTURA, _tramo(len(sol.celdas))).observe(segundos)
    TRABAJOS.labels(ARQUITECTURA, "ok").inc()

    return {
        "trabajo_id": str(uuid.uuid4()),
        "parcela_id": sol.parcela_id,
        "version_servicio": VERSION_SERVICIO,
        "arquitectura": ARQUITECTURA,
        "nodo": NODO,
        "n_celdas": len(sol.celdas),
        "k": sol.k,
        "limites_tamano": {"min": r.limites[0], "max": r.limites[1]},
        "tamanos": r.tamanos,
        "iteraciones": r.iteraciones,
        "inercia": round(r.inercia, 6),
        "silueta": None if r.silueta is None else round(r.silueta, 6),
        "hash_resultado": r.hash_resultado,
        "tiempo_calculo_ms": round(segundos * 1000, 3),
        "centroides": [dict(zip(sol.variables, map(lambda v: round(float(v), 6), fila))) for fila in r.centroides],
        "zonas": [{"id": c.id, "zona": int(z)} for c, z in zip(sol.celdas, r.etiquetas)],
    }


@app.get("/metrics")
def metricas():
    # Con varios procesos uvicorn, las métricas se agregan desde PROMETHEUS_MULTIPROC_DIR.
    if os.getenv("PROMETHEUS_MULTIPROC_DIR"):
        registro = CollectorRegistry()
        multiprocess.MultiProcessCollector(registro)
        return Response(generate_latest(registro), media_type=CONTENT_TYPE_LATEST)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
