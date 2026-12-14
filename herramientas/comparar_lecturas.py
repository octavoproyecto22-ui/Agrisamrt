"""Compara las lecturas generadas en el edge con las que guardó la ingesta.

Sirve para la carga MQTT, las pruebas de corte de red y las lecturas durante el caos.
Fase 1 (sin sistema): las lecturas recibidas vienen de contador_mqtt.py (--recibidos).
Fase 2 (con sistema): vienen de la ingesta (--ingesta).

  Con el simulador (usa su enviados.csv):
    python herramientas/comparar_lecturas.py --ingesta http://100.x.y.z:8001 --corrida estres-fog \\
        --enviados resultados/estres/ingesta-fog/enviados.csv
  Con el gateway real (número de lecturas que muestra el monitor serie de los nodos):
    python herramientas/comparar_lecturas.py --ingesta http://100.x.y.z:8001 --corrida campo-001 --generadas 240

Pérdida (%) = 100 · (1 − lecturas únicas recibidas / lecturas generadas). Los reenvíos no cuentan dos veces.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import urllib.request
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    origen = ap.add_mutually_exclusive_group(required=True)
    origen.add_argument("--ingesta", help="URL base de la ingesta, p. ej. http://100.x.y.z:8001 (Fase 2)")
    origen.add_argument("--recibidos", type=Path, help="recibidos.csv de contador_mqtt.py (Fase 1)")
    ap.add_argument("--corrida", default="", help="obligatoria con --ingesta")
    ap.add_argument("--eventos", type=Path, help="eventos de corte (ts_ms,evento) para calcular la recuperación")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--enviados", type=Path, help="enviados.csv del simulador")
    g.add_argument("--generadas", type=int, help="total de lecturas generadas por los nodos reales")
    ap.add_argument("--salida", type=Path, help="archivo .txt o .json donde guardar el resultado")
    a = ap.parse_args()

    if a.ingesta:
        with urllib.request.urlopen(f"{a.ingesta}/corridas/{a.corrida}/exportar", timeout=60) as r:
            filas = list(csv.DictReader(io.StringIO(r.read().decode())))
    else:
        with a.recibidos.open(newline="", encoding="utf-8") as f:
            filas = list(csv.DictReader(f))
    recepcion = {}
    for f in filas:
        recepcion.setdefault((f["nodo"], int(f["seq"])), (int(f["ts_origen_ms"]), int(f["ts_recepcion_ms"])))
    recibidas = set(recepcion)
    if a.enviados:
        with a.enviados.open(newline="", encoding="utf-8") as f:
            generadas = {(x["nodo"], int(x["seq"])) for x in csv.DictReader(f)}
        recibidas &= generadas
        total = len(generadas)
        faltantes = sorted(generadas - recibidas)
    else:
        total, faltantes = a.generadas, None
    r = {
        "corrida": a.corrida,
        "generadas": total,
        "recibidas_unicas": len(recibidas),
        "perdidas": total - len(recibidas),
        "perdida_pct": round(100 * (1 - len(recibidas) / total), 3) if total else None,
        "primeras_faltantes": [f"{n}#{s}" for n, s in faltantes[:20]] if faltantes is not None else "no disponible",
    }
    retardos = sorted(tr - to for k, (to, tr) in recepcion.items() if k in recibidas)
    if retardos:
        r["retardo_p50_ms"] = retardos[len(retardos) // 2]
        r["retardo_p95_ms"] = retardos[min(len(retardos) - 1, int(0.95 * len(retardos)))]
    if a.eventos:
        # Recuperación = desde que vuelve la red hasta que llega lo acumulado y la primera lectura nueva.
        with a.eventos.open(newline="", encoding="utf-8") as f:
            ev = sorted(csv.DictReader(f), key=lambda e: int(e["ts_ms"]))
        ini = next((int(e["ts_ms"]) for e in ev if e["evento"] == "inicio_corte"), None)
        fin = next((int(e["ts_ms"]) for e in ev if e["evento"] == "fin_corte"), None)
        if ini and fin:
            durante = [tr for (to, tr) in recepcion.values() if ini <= to <= fin]
            despues = sorted((to, tr) for (to, tr) in recepcion.values() if to > fin)
            cand = durante + ([despues[0][1]] if despues else [])
            r["corte_s"] = round((fin - ini) / 1000, 1)
            r["recuperacion_s"] = round(max(0, max(cand) - fin) / 1000, 1) if cand else None
    texto = json.dumps(r, indent=2, ensure_ascii=False)
    if a.salida:
        a.salida.parent.mkdir(parents=True, exist_ok=True)
        a.salida.write_text(texto, encoding="utf-8")
    print(texto)


if __name__ == "__main__":
    main()
