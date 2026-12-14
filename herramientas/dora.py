"""Métricas DORA de cada grupo, calculadas igual para las tres arquitecturas.

Fuentes:
  * resultados/dora/despliegues.csv  — lo escribe deploy/levantar.sh en cada `up`
    (inicio, fin, arquitectura, commit, autor, exito|fallo; éxito = /salud responde en 2 min)
  * el historial de git del repositorio (hora de cada commit)

Métricas (definiciones de DORA):
  1. Frecuencia de despliegue        despliegues exitosos por semana
  2. Tiempo de espera de cambios     mediana (horas) entre el commit y el despliegue exitoso que lo pone en marcha
  3. Tasa de fallo de cambios        % de despliegues con resultado "fallo"
  4. Tiempo de recuperación          mediana (min) entre un despliegue fallido y el siguiente exitoso

Uso:  python herramientas/dora.py --despliegues resultados/dora/despliegues.csv [--arq fog] [--json salida.json]
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import subprocess
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def fecha(texto: str) -> datetime:
    return datetime.fromisoformat(texto)


def hora_commit(commit: str) -> datetime | None:
    try:
        salida = subprocess.run(["git", "-C", str(RAIZ), "show", "-s", "--format=%cI", commit],
                                capture_output=True, text=True, check=True).stdout.strip()
        return fecha(salida)
    except (subprocess.CalledProcessError, ValueError):
        return None


def commits_entre(anterior: str | None, actual: str) -> list[str]:
    rango = f"{anterior}..{actual}" if anterior else actual
    try:
        salida = subprocess.run(["git", "-C", str(RAIZ), "rev-list", rango],
                                capture_output=True, text=True, check=True).stdout.split()
        return salida if anterior else salida[:1]
    except subprocess.CalledProcessError:
        return [actual]


def calcular(filas: list[dict]) -> dict:
    filas = sorted(filas, key=lambda f: f["ts_fin"])
    if not filas:
        return {"despliegues": 0}
    exitos = [f for f in filas if f["resultado"] == "exito"]
    fallos = [f for f in filas if f["resultado"] != "exito"]
    dias = max(1.0, (fecha(filas[-1]["ts_fin"]) - fecha(filas[0]["ts_inicio"])).total_seconds() / 86400)

    esperas, previo = [], None
    for f in exitos:
        if f["commit"] != previo:
            for c in commits_entre(previo, f["commit"]):
                h = hora_commit(c)
                if h:
                    esperas.append((fecha(f["ts_fin"]) - h).total_seconds() / 3600)
        previo = f["commit"]

    recuperaciones = []
    for i, f in enumerate(filas):
        if f["resultado"] != "exito" and (i == 0 or filas[i - 1]["resultado"] == "exito"):
            siguiente = next((g for g in filas[i + 1:] if g["resultado"] == "exito"), None)
            if siguiente:
                recuperaciones.append((fecha(siguiente["ts_fin"]) - fecha(f["ts_fin"])).total_seconds() / 60)

    return {
        "despliegues": len(filas),
        "despliegues_exitosos": len(exitos),
        "periodo_dias": round(dias, 1),
        "frecuencia_despliegue_por_semana": round(len(exitos) / dias * 7, 2),
        "tiempo_espera_cambios_mediana_h": round(statistics.median(esperas), 2) if esperas else None,
        "tasa_fallo_cambios_pct": round(100 * len(fallos) / len(filas), 1),
        "tiempo_recuperacion_mediana_min": round(statistics.median(recuperaciones), 1) if recuperaciones else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--despliegues", type=Path, default=RAIZ / "resultados" / "dora" / "despliegues.csv")
    ap.add_argument("--arq", choices=["cloud", "fog", "hibrida"])
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    with a.despliegues.open(newline="", encoding="utf-8") as f:
        filas = [r for r in csv.DictReader(f) if not a.arq or r["arquitectura"] == a.arq]
    arqs = [a.arq] if a.arq else sorted({r["arquitectura"] for r in filas})
    r = {q: calcular([f for f in filas if f["arquitectura"] == q]) for q in arqs}
    texto = json.dumps(r, indent=2, ensure_ascii=False)
    if a.json:
        a.json.write_text(texto, encoding="utf-8")
    print(texto)


if __name__ == "__main__":
    main()
