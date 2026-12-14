"""Sonda SRE: mide la disponibilidad y la latencia de /salud, y calcula el presupuesto de error.

Consulta cada --intervalo segundos los endpoints de salud de una arquitectura y registra
cada respuesta. Al terminar (o con Ctrl+C) calcula:

* SLI de disponibilidad = sondeos correctos / sondeos totales (%)
* SLI de latencia       = p95 del tiempo de respuesta de /salud (ms)
* Incidentes            = periodos continuos con fallas, con su duración (tiempo de restauración)
* Presupuesto de error  = (1 − SLO) del periodo y cuánto se consumió

Los SLO vienen de pruebas/sre/slo.json (iguales para las tres arquitecturas).

Uso (desde el computador del docente, por Tailscale):
  Fase 2: python pruebas/sre/sondeo_slo.py --arq fog --base http://100.x.y.z --duracion-min 60
  Fase 1: python pruebas/sre/sondeo_slo.py --arq fog --base http://100.x.y.z --puertos 8000 --tcp 1883 \
              --slo pruebas/infra/slo_infra.json --salida resultados/infra/fog/sre_24h --duracion-min 1440
Salidas en resultados/sre/<arq>/: sondeo.csv, incidentes.csv y slo.json
"""

from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def sondear(url: str, timeout: float) -> tuple[bool, float]:
    inicio = time.perf_counter()
    if url.startswith("tcp://"):  # broker MQTT: basta con que acepte la conexión
        import socket
        host, puerto = url[6:].rsplit(":", 1)
        try:
            with socket.create_connection((host, int(puerto)), timeout=timeout):
                ok = True
        except OSError:
            ok = False
        return ok, (time.perf_counter() - inicio) * 1000
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            ok = r.status == 200 and b'"ok"' in r.read()
    except Exception:
        ok = False
    return ok, (time.perf_counter() - inicio) * 1000


def p95(valores: list[float]) -> float | None:
    if not valores:
        return None
    v = sorted(valores)
    return round(v[min(len(v) - 1, int(0.95 * len(v)))], 1)


def incidentes(filas: list[dict]) -> list[dict]:
    """Agrupa sondeos fallidos consecutivos de un mismo endpoint en incidentes."""
    salida, abiertos = [], {}
    for f in filas:
        k = f["endpoint"]
        if f["ok"] == "0" and k not in abiertos:
            abiertos[k] = int(f["ts_ms"])
        elif f["ok"] == "1" and k in abiertos:
            ini = abiertos.pop(k)
            salida.append({"endpoint": k, "inicio_ms": ini, "fin_ms": int(f["ts_ms"]),
                           "duracion_s": round((int(f["ts_ms"]) - ini) / 1000, 1)})
    for k, ini in abiertos.items():
        salida.append({"endpoint": k, "inicio_ms": ini, "fin_ms": None, "duracion_s": None})
    return salida


def resumir(filas: list[dict], slo: dict) -> dict:
    total = len(filas)
    buenos = sum(f["ok"] == "1" for f in filas)
    disp = 100 * buenos / total if total else 0.0
    presupuesto = 100 - slo["disponibilidad_pct"]
    consumido = 100 - disp
    lat = p95([float(f["latencia_ms"]) for f in filas if f["ok"] == "1"])
    inc = incidentes(filas)
    cerrados = [i["duracion_s"] for i in inc if i["duracion_s"] is not None]
    return {
        "sondeos": total,
        "disponibilidad_pct": round(disp, 3),
        "slo_disponibilidad_pct": slo["disponibilidad_pct"],
        "cumple_slo_disponibilidad": disp >= slo["disponibilidad_pct"],
        "presupuesto_error_pct": round(presupuesto, 3),
        "presupuesto_consumido_pct_del_total": round(100 * consumido / presupuesto, 1) if presupuesto else None,
        "latencia_salud_p95_ms": lat,
        "slo_latencia_salud_p95_ms": slo["latencia_salud_p95_ms"],
        "cumple_slo_latencia": lat is not None and lat <= slo["latencia_salud_p95_ms"],
        "incidentes": len(inc),
        "tiempo_restauracion_medio_s": round(sum(cerrados) / len(cerrados), 1) if cerrados else None,
        "tiempo_restauracion_max_s": max(cerrados) if cerrados else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arq", required=True, choices=["cloud", "fog", "hibrida"])
    ap.add_argument("--base", required=True, help="http://IP (sin puerto)")
    ap.add_argument("--duracion-min", type=float, default=60)
    ap.add_argument("--intervalo", type=float, default=5)
    ap.add_argument("--timeout", type=float, default=3)
    ap.add_argument("--puertos", default="8000,8001", help="puertos HTTP con /salud (Fase 1: 8000)")
    ap.add_argument("--tcp", default="", help="puertos TCP a comprobar, p. ej. 1883 para el broker")
    ap.add_argument("--slo", type=Path, default=RAIZ / "pruebas" / "sre" / "slo.json")
    ap.add_argument("--salida", type=Path, help="carpeta de resultados (por defecto resultados/sre/<arq>)")
    a = ap.parse_args()

    slo = json.loads(a.slo.read_text(encoding="utf-8"))
    host = a.base.split("://", 1)[-1]
    endpoints = {f"http:{p}": f"{a.base}:{p}/salud" for p in a.puertos.split(",") if p}
    endpoints.update({f"tcp:{p}": f"tcp://{host}:{p}" for p in a.tcp.split(",") if p})
    salida = a.salida or RAIZ / "resultados" / "sre" / a.arq
    salida.mkdir(parents=True, exist_ok=True)
    ruta = salida / "sondeo.csv"
    fin = time.time() + a.duracion_min * 60

    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts_ms", "endpoint", "ok", "latencia_ms"])
        try:
            while time.time() < fin:
                ciclo = time.time()
                for nombre, url in endpoints.items():
                    ok, ms = sondear(url, a.timeout)
                    w.writerow([int(time.time() * 1000), nombre, int(ok), round(ms, 1)])
                f.flush()
                time.sleep(max(0.0, a.intervalo - (time.time() - ciclo)))
        except KeyboardInterrupt:
            pass

    with ruta.open(newline="", encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    with (salida / "incidentes.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["endpoint", "inicio_ms", "fin_ms", "duracion_s"])
        w.writeheader()
        w.writerows(incidentes(filas))
    r = {"arquitectura": a.arq, **resumir(filas, slo)}
    (salida / "slo.json").write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(r, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
