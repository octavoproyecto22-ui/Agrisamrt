"""Suscriptor que registra las lecturas que llegan al broker (Fase 1, sin el sistema).

Hace el papel de la ingesta mientras no se instala el sistema: se suscribe al tópico de
una corrida y guarda cada lectura recibida, sin duplicados, en recibidos.csv
(nodo, seq, ts_origen_ms, ts_recepcion_ms). Luego se compara con comparar_lecturas.py.

  python herramientas/contador_mqtt.py --broker <IP> --corrida carga-fog --duracion-s 720 \
      --salida resultados/infra/fog/carga/recibidos.csv
Lee MQTT_USUARIO y MQTT_CLAVE del entorno. Ejecutar en el computador del laboratorio.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--broker", required=True)
    ap.add_argument("--puerto", type=int, default=1883)
    ap.add_argument("--corrida", required=True)
    ap.add_argument("--duracion-s", type=float, default=600)
    ap.add_argument("--salida", type=Path, required=True)
    ap.add_argument("--usuario", default=os.getenv("MQTT_USUARIO"))
    ap.add_argument("--clave", default=os.getenv("MQTT_CLAVE"))
    a = ap.parse_args()
    a.salida.parent.mkdir(parents=True, exist_ok=True)

    vistos: set[tuple[str, int]] = set()
    lock = threading.Lock()
    f = a.salida.open("w", newline="", encoding="utf-8")
    w = csv.writer(f)
    w.writerow(["nodo", "seq", "ts_origen_ms", "ts_recepcion_ms"])

    def al_mensaje(_c, _u, msg):
        t = int(time.time() * 1000)
        try:
            d = json.loads(msg.payload)
            clave = (str(d["nodo"]), int(d["seq"]))
        except (ValueError, KeyError, TypeError):
            return
        with lock:
            if clave not in vistos:
                vistos.add(clave)
                w.writerow([clave[0], clave[1], int(d["ts"]), t])

    def al_conectar(c, _u, _f, rc, _p=None):
        c.subscribe(f"agrismart/{a.corrida}/lecturas", qos=1)
        print(f"Conectado (rc={rc}); escuchando agrismart/{a.corrida}/lecturas")

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"contador-{a.corrida}", clean_session=False)
    if a.usuario:
        c.username_pw_set(a.usuario, a.clave)
    c.on_message, c.on_connect = al_mensaje, al_conectar
    c.connect(a.broker, a.puerto, keepalive=15)
    c.loop_start()
    try:
        fin = time.time() + a.duracion_s
        while time.time() < fin:
            time.sleep(1)
            with lock:
                f.flush()
    except KeyboardInterrupt:
        pass
    c.loop_stop()
    c.disconnect()
    f.close()
    print(f"Lecturas únicas recibidas: {len(vistos)} → {a.salida}")


if __name__ == "__main__":
    main()
