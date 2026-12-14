"""Genera los conjuntos de entrada del experimento (300, 1000 y 2500 celdas).

Mientras no esté listo el dataset final (SoilGrids + muestras de laboratorio),
este script produce celdas sintéticas con estructura espacial sobre una parcela de
~6 ha de la parroquia 11 de Noviembre. Las variables imitan las de SoilGrids
(pH, carbono orgánico, arcilla, arena, CIC) más la humedad medida en campo.

Uso:
    python herramientas/generar_celdas.py --salida datos/            # los tres tamaños
    python herramientas/generar_celdas.py --desde-csv suelo.csv ...  # dataset real

El CSV real debe tener columnas: id,x,y,<variables...>
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

VARIABLES = ["ph", "carbono_organico", "arcilla", "arena", "cic", "humedad"]
# media y desviación aproximadas para suelos andinos de Cotopaxi (sintético)
PARAMETROS = {
    "ph": (6.4, 0.45),
    "carbono_organico": (2.8, 0.9),   # %
    "arcilla": (18.0, 5.0),           # %
    "arena": (52.0, 9.0),             # %
    "cic": (14.0, 4.0),               # cmol(+)/kg
    "humedad": (28.0, 7.0),           # % volumétrico
}
ORIGEN_UTM = (765000.0, 9895000.0)    # referencia aproximada (WGS84 / UTM 17S)
LADO_PARCELA_M = 245.0                # ~6 ha


def campo_suave(xy: np.ndarray, rng: np.random.Generator, n_focos: int = 6) -> np.ndarray:
    focos = rng.uniform(0, LADO_PARCELA_M, size=(n_focos, 2))
    pesos = rng.normal(0, 1, size=n_focos)
    alcance = rng.uniform(40, 110, size=n_focos)
    d2 = ((xy[:, None, :] - focos[None]) ** 2).sum(-1)
    z = (pesos * np.exp(-d2 / (2 * alcance**2))).sum(1)
    return (z - z.mean()) / (z.std() or 1)


def generar(n: int, semilla: int = 2026) -> dict:
    rng = np.random.default_rng(semilla + n)
    lado = math.ceil(math.sqrt(n))
    paso = LADO_PARCELA_M / lado
    xs, ys = np.meshgrid(np.arange(lado), np.arange(lado))
    xy = np.c_[xs.ravel(), ys.ravel()][:n] * paso + paso / 2
    comunes = campo_suave(xy, rng)  # correlación entre variables (textura/materia orgánica)
    celdas_vals = {}
    for i, v in enumerate(VARIABLES):
        media, desv = PARAMETROS[v]
        propio = campo_suave(xy, rng)
        signo = -1 if v == "arena" else 1
        z = 0.6 * signo * comunes + 0.6 * propio + 0.25 * rng.normal(size=n)
        celdas_vals[v] = media + desv * z
    celdas = []
    for j in range(n):
        celdas.append({
            "id": f"c{j:05d}",
            "x": round(ORIGEN_UTM[0] + float(xy[j, 0]), 2),
            "y": round(ORIGEN_UTM[1] + float(xy[j, 1]), 2),
            "valores": {v: round(float(celdas_vals[v][j]), 4) for v in VARIABLES},
        })
    return solicitud(celdas, f"sintetica-{n}")


def solicitud(celdas: list[dict], parcela: str) -> dict:
    return {"parcela_id": parcela, "variables": VARIABLES, "k": 3, "semilla": 42,
            "tolerancia": 0.2, "calcular_silueta": True, "celdas": celdas}


def desde_csv(ruta: Path) -> dict:
    with ruta.open(newline="", encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    variables = [c for c in filas[0] if c not in ("id", "x", "y")]
    celdas = [{"id": r["id"], "x": float(r["x"]), "y": float(r["y"]),
               "valores": {v: float(r[v]) for v in variables}} for r in filas]
    s = solicitud(celdas, ruta.stem)
    s["variables"] = variables
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--salida", default="datos", type=Path)
    ap.add_argument("--tamanos", default="300,1000,2500")
    ap.add_argument("--desde-csv", type=Path)
    a = ap.parse_args()
    a.salida.mkdir(parents=True, exist_ok=True)
    if a.desde_csv:
        s = desde_csv(a.desde_csv)
        destino = a.salida / f"celdas_{len(s['celdas'])}.json"
        destino.write_text(json.dumps(s), encoding="utf-8")
        print(destino)
        return
    for n in map(int, a.tamanos.split(",")):
        destino = a.salida / f"celdas_{n}.json"
        destino.write_text(json.dumps(generar(n)), encoding="utf-8")
        print(destino)


if __name__ == "__main__":
    main()
