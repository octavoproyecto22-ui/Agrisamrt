"""Comprueba que las tres arquitecturas están configuradas por igual.

Genera la configuración EFECTIVA de cada una (docker compose config) y la compara
servicio por servicio: imagen, recursos (CPU, memoria), variables de entorno, puertos,
volúmenes y comandos. Solo se aceptan como diferencias:

  1. el valor de ARQUITECTURA (etiqueta) y el nombre del proyecto;
  2. el sincronizador fog → S3 de la híbrida (parte de su definición).

Cualquier otra diferencia hace fallar la verificación (código de salida 1).
La salida es la evidencia configuracion.md que entrega cada grupo.

Uso:  python herramientas/verificar_configuracion.py [--informe resultados/configuracion.md]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ARQS = ["cloud", "fog", "hibrida"]
PROPIOS = {"hibrida": {"sincronizador", "minio", "minio-bucket"}}
CAMPOS = ["image", "cpus", "mem_limit", "environment", "ports", "volumes", "command", "build", "privileged", "entrypoint", "pid"]


FASE = "sistema"


def config(arq: str) -> dict:
    entorno = {**os.environ}
    entorno.setdefault("MQTT_USUARIO", "verificacion")
    entorno.setdefault("MQTT_CLAVE", "verificacion")
    script = "levantar_infra.sh" if FASE == "infra" else "levantar.sh"
    salida = subprocess.run([str(RAIZ / "deploy" / script), arq, "config", "--format", "json"],
                            check=True, capture_output=True, text=True, env=entorno).stdout
    return json.loads(salida)


def normalizar(valor, arq: str):
    """Quita la etiqueta de la arquitectura para comparar el resto."""
    texto = json.dumps(valor, sort_keys=True).replace(f"agrismart-{arq}", "agrismart-<ARQ>").replace(f"infra-{arq}", "infra-<ARQ>")
    for k in ("MQTT_USUARIO", "MQTT_CLAVE"):  # nunca imprimir credenciales en el informe
        if os.getenv(k):
            texto = texto.replace(os.environ[k], "<oculto>")
    v = json.loads(texto)
    if isinstance(v, dict) and v.get("ARQUITECTURA") == arq:
        v["ARQUITECTURA"] = "<ARQ>"
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--informe", type=Path)
    ap.add_argument("--fase", choices=["infra", "sistema"], default="sistema",
                    help="infra = Fase 1 (deploy/infra.yml); sistema = Fase 2 (deploy/base.yml)")
    a = ap.parse_args()
    global FASE
    FASE = a.fase
    if FASE == "infra":
        PROPIOS.clear()  # en la Fase 1 las tres tienen exactamente los mismos contenedores

    cfg = {q: config(q) for q in ARQS}
    filas, diferencias = [], []
    comunes = set.intersection(*(set(cfg[q]["services"]) - PROPIOS.get(q, set()) for q in ARQS))
    for q in ARQS:
        sobrantes = set(cfg[q]["services"]) - comunes - PROPIOS.get(q, set())
        if sobrantes:
            diferencias.append(f"{q}: servicios no permitidos {sorted(sobrantes)}")

    for srv in sorted(comunes):
        for campo in CAMPOS:
            valores = {q: normalizar(cfg[q]["services"][srv].get(campo), q) for q in ARQS}
            iguales = all(valores[q] == valores["cloud"] for q in ARQS)
            if valores["cloud"] is None and iguales:
                continue
            if not iguales:
                diferencias.append(f"{srv}.{campo}: " + "; ".join(f"{q}={valores[q]}" for q in ARQS))
            muestra = valores["cloud"]
            if isinstance(muestra, (dict, list)):
                muestra = f"{len(muestra)} elementos"
            filas.append(f"| {srv} | {campo} | {muestra} | {'igual' if iguales else '**DIFERENTE**'} |")

    lineas = [f"# Verificación de configuración de las tres arquitecturas (fase: {FASE})", "",
              "| Servicio | Parámetro | Valor (cloud) | Cloud = Fog = Híbrida |", "|---|---|---|---|", *filas, "",
              "Diferencias permitidas: etiqueta ARQUITECTURA; sincronizador fog → S3 (solo híbrida).", ""]
    if diferencias:
        lineas += ["## DIFERENCIAS NO PERMITIDAS", *[f"- {d}" for d in diferencias]]
    else:
        lineas.append("**Resultado: las tres arquitecturas tienen la misma configuración.**")
    texto = "\n".join(lineas)
    print(texto)
    if a.informe:
        a.informe.parent.mkdir(parents=True, exist_ok=True)
        a.informe.write_text(texto, encoding="utf-8")
    sys.exit(1 if diferencias else 0)


if __name__ == "__main__":
    main()
