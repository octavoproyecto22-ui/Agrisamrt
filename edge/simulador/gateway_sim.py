"""Simulador de la capa edge (nodos LoRa + gateway ESP32) para los experimentos de laboratorio.

Reproduce con exactitud la política de envío del firmware del gateway, para poder hacer
pruebas automáticas y repetibles en el laboratorio (las placas reales se usan en las
visitas de campo):

* modo "volatil"   (cloud y fog): si el gateway no tiene conexión con el broker en el
  momento de generar la lectura, la lectura se pierde, como ocurre con un ESP32 sin
  almacenamiento persistente.
* modo "persistente" (híbrida): cada lectura se escribe primero en una cola local
  (equivalente a LittleFS en el ESP32) y se borra solo cuando el broker confirma la
  recepción (PUBACK, QoS 1). Al reconectar se reenvía en orden (store-and-forward).

En ambos modos se publica con QoS 1, el mismo tópico y el mismo formato de mensaje,
de modo que la única diferencia entre arquitecturas en la capa edge es la persistencia.

Salidas (en --salida):
    enviados.csv  una fila por lectura generada: nodo, seq, ts_generacion_ms, estado_inicial
    eventos.csv   cambios de conexión: ts_ms, evento (conectado / desconectado)
    resumen.json  totales de la corrida
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import random
import sqlite3
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt

log = logging.getLogger("edge")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def ahora_ms() -> int:
    return int(time.time() * 1000)


class ColaPersistente:
    """Cola FIFO en disco (SQLite) que sobrevive a cortes y reinicios del gateway."""

    def __init__(self, ruta: str):
        self.con = sqlite3.connect(ruta, check_same_thread=False, isolation_level=None)
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("CREATE TABLE IF NOT EXISTS cola (id INTEGER PRIMARY KEY AUTOINCREMENT, topico TEXT, carga BLOB)")
        self.lock = threading.Lock()

    def encolar(self, topico: str, carga: bytes) -> None:
        with self.lock:
            self.con.execute("INSERT INTO cola (topico, carga) VALUES (?, ?)", (topico, carga))

    def siguientes(self, desde_id: int, n: int) -> list[tuple[int, str, bytes]]:
        with self.lock:
            return self.con.execute("SELECT id, topico, carga FROM cola WHERE id > ? ORDER BY id LIMIT ?",
                                    (desde_id, n)).fetchall()

    def borrar(self, id_: int) -> None:
        with self.lock:
            self.con.execute("DELETE FROM cola WHERE id = ?", (id_,))

    def tamano(self) -> int:
        with self.lock:
            return self.con.execute("SELECT COUNT(*) FROM cola").fetchone()[0]


class Gateway:
    def __init__(self, a: argparse.Namespace):
        self.a = a
        self.conectado = threading.Event()
        self.salida = Path(a.salida)
        self.salida.mkdir(parents=True, exist_ok=True)
        self.eventos = open(self.salida / "eventos.csv", "w", newline="", encoding="utf-8")
        self.w_eventos = csv.writer(self.eventos)
        self.w_eventos.writerow(["ts_ms", "evento"])
        self.cola = ColaPersistente(a.cola) if a.modo == "persistente" else None
        self.en_vuelo: dict[int, int] = {}      # mid MQTT -> id en la cola
        self.cursor = 0                          # último id de la cola ya publicado
        self.lock = threading.Lock()

        self.cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                   client_id=f"gw-{a.corrida}", clean_session=True)
        if a.usuario:
            self.cliente.username_pw_set(a.usuario, a.clave)
        self.cliente.max_inflight_messages_set(a.ventana)
        self.cliente.reconnect_delay_set(min_delay=1, max_delay=4)
        self.cliente.on_connect = self._al_conectar
        self.cliente.on_disconnect = self._al_desconectar
        self.cliente.on_publish = self._al_publicar

    # --- callbacks ---
    def _evento(self, nombre: str):
        self.w_eventos.writerow([ahora_ms(), nombre])
        self.eventos.flush()

    def _al_conectar(self, _c, _u, _f, rc, _p=None):
        if rc == 0:
            with self.lock:
                self.en_vuelo.clear()
                self.cursor = 0          # reenviar todo lo pendiente (al menos una vez)
            self.conectado.set()
            self._evento("conectado")
            log.info("Conectado al broker")

    def _al_desconectar(self, _c, _u, _f, rc, _p=None):
        if self.conectado.is_set():
            self._evento("desconectado")
            log.warning("Desconectado del broker (rc=%s)", rc)
        self.conectado.clear()

    def _al_publicar(self, _c, _u, mid, _rc=None, _p=None):
        if self.cola is None:
            return
        with self.lock:
            id_ = self.en_vuelo.pop(mid, None)
        if id_ is not None:
            self.cola.borrar(id_)

    # --- envío ---
    def _vaciar_cola(self):
        """Publica desde la cola persistente respetando la ventana de mensajes en vuelo."""
        while not self._detener.is_set():
            if self.conectado.is_set():
                with self.lock:
                    libres = self.a.ventana - len(self.en_vuelo)
                    desde = self.cursor
                if libres > 0:
                    for id_, topico, carga in self.cola.siguientes(desde, libres):
                        info = self.cliente.publish(topico, carga, qos=1)
                        if info.rc != mqtt.MQTT_ERR_SUCCESS:
                            break
                        with self.lock:
                            self.en_vuelo[info.mid] = id_
                            self.cursor = id_
            time.sleep(0.02)

    def ejecutar(self) -> dict:
        a = self.a
        self._detener = threading.Event()
        self.cliente.connect_async(a.broker, a.puerto, keepalive=a.keepalive)
        self.cliente.loop_start()
        self.conectado.wait(timeout=30)
        if self.cola is not None:
            threading.Thread(target=self._vaciar_cola, daemon=True).start()

        rng = random.Random(a.semilla)
        topico = f"agrismart/{a.corrida}/lecturas"
        generadas = descartadas = 0
        with open(self.salida / "enviados.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["nodo", "seq", "ts_generacion_ms", "estado_inicial"])
            inicio = time.monotonic()
            seq = 0
            while time.monotonic() - inicio < a.duracion_s:
                seq += 1
                ciclo = time.monotonic()
                for n in range(1, a.nodos + 1):
                    nodo = f"n{n:02d}"
                    ts = ahora_ms()
                    carga = json.dumps({
                        "corrida": a.corrida, "nodo": nodo, "seq": seq, "ts": ts,
                        "valores": {"humedad": round(rng.gauss(28, 4), 2),
                                    "temperatura": round(rng.gauss(14, 3), 2),
                                    "humedad_aire": round(rng.gauss(70, 8), 2)},
                    }, separators=(",", ":")).encode()
                    generadas += 1
                    if self.cola is not None:
                        self.cola.encolar(topico, carga)
                        estado = "encolada"
                    elif self.conectado.is_set() and \
                            self.cliente.publish(topico, carga, qos=1).rc == mqtt.MQTT_ERR_SUCCESS:
                        estado = "publicada"
                    else:
                        estado = "descartada"
                        descartadas += 1
                    w.writerow([nodo, seq, ts, estado])
                f.flush()
                time.sleep(max(0.0, a.intervalo_s - (time.monotonic() - ciclo)))

        # Espera final para que se vacíe la cola o se confirmen los mensajes en vuelo.
        limite = time.monotonic() + a.espera_final_s
        while time.monotonic() < limite:
            pendientes = self.cola.tamano() if self.cola is not None else len(self.cliente._out_messages)
            if pendientes == 0:
                break
            time.sleep(0.5)
        restante = self.cola.tamano() if self.cola is not None else None
        self._detener.set()
        self.cliente.loop_stop()
        self.cliente.disconnect()
        self.eventos.close()

        resumen = {"corrida": a.corrida, "modo": a.modo, "nodos": a.nodos, "generadas": generadas,
                   "descartadas_en_origen": descartadas, "pendientes_en_cola_al_final": restante}
        (self.salida / "resumen.json").write_text(json.dumps(resumen, indent=2), encoding="utf-8")
        log.info("Resumen: %s", resumen)
        return resumen


def argumentos(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--broker", required=True)
    ap.add_argument("--puerto", type=int, default=1883)
    ap.add_argument("--usuario", default=os.getenv("MQTT_USUARIO"), help="por defecto, MQTT_USUARIO")
    ap.add_argument("--clave", default=os.getenv("MQTT_CLAVE"), help="por defecto, MQTT_CLAVE")
    ap.add_argument("--corrida", required=True, help="identificador único de la corrida")
    ap.add_argument("--modo", choices=["volatil", "persistente"], required=True)
    ap.add_argument("--nodos", type=int, default=10)
    ap.add_argument("--intervalo-s", type=float, default=1.0)
    ap.add_argument("--duracion-s", type=float, default=600)
    ap.add_argument("--espera-final-s", type=float, default=120)
    ap.add_argument("--keepalive", type=int, default=10)
    ap.add_argument("--ventana", type=int, default=20, help="mensajes QoS1 en vuelo")
    ap.add_argument("--cola", default="/tmp/cola_edge.db")
    ap.add_argument("--salida", default="resultados/edge")
    ap.add_argument("--semilla", type=int, default=42)
    return ap.parse_args(argv)


if __name__ == "__main__":
    Gateway(argumentos()).ejecutar()
