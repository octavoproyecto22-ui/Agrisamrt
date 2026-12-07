"""Ingesta MQTT -> API, con cola SQLite persistente e idempotencia nodo/secuencia."""
import json
import logging
import os
import sqlite3
import threading
import time

import httpx
import paho.mqtt.client as mqtt

logging.basicConfig(level=logging.INFO, format="%(asctime)s ingest %(levelname)s %(message)s")
log = logging.getLogger("ingest")
QUEUE = "/estado/cola.sqlite"
API = os.environ["API_URL"].rstrip("/")


def conectar():
    con = sqlite3.connect(QUEUE, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    return con


with conectar() as con:
    con.execute("CREATE TABLE IF NOT EXISTS cola (id INTEGER PRIMARY KEY, cuerpo TEXT NOT NULL)")


def on_connect(cli, _data, _flags, reason, _properties):
    if reason.is_failure:
        log.error("MQTT rechazo la conexion")
        return
    cli.subscribe("agrismart/lecturas/#", qos=1)
    log.info("MQTT conectado")


def on_message(cli, _data, msg):
    try:
        lectura = json.loads(msg.payload)
        if not all(k in lectura for k in ("nodo_id", "secuencia", "medido_en")):
            raise ValueError("faltan campos requeridos")
        with conectar() as con:
            con.execute("INSERT INTO cola(cuerpo) VALUES (?)", (json.dumps(lectura),))
        cli.ack(msg.mid, msg.qos)
    except (ValueError, TypeError):
        log.error("Mensaje invalido descartado en %s", msg.topic)
        cli.ack(msg.mid, msg.qos)
    except sqlite3.Error:
        log.exception("No se pudo persistir; mensaje sin confirmar")
        cli.disconnect()


def enviar():
    with httpx.Client(timeout=15) as http:
        while True:
            try:
                with conectar() as con:
                    filas = con.execute("SELECT id,cuerpo FROM cola ORDER BY id LIMIT 100").fetchall()
                if not filas:
                    time.sleep(1)
                    continue
                r = http.post(API + "/v1/lecturas", json={
                    "origen": "mqtt", "lecturas": [json.loads(f[1]) for f in filas]})
                r.raise_for_status()
                with conectar() as con:
                    con.executemany("DELETE FROM cola WHERE id=?", [(f[0],) for f in filas])
                log.info("Lecturas entregadas: %s", len(filas))
            except (httpx.HTTPError, sqlite3.Error):
                log.warning("API o cola no disponible; se conserva el lote para reintentar")
                time.sleep(5)


threading.Thread(target=enviar, daemon=True).start()
cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="agrismart-ingest",
                      clean_session=False, manual_ack=True)
cliente.username_pw_set(os.environ["MQTT_USER"], os.environ["MQTT_PASS"])
cliente.on_connect = on_connect
cliente.on_message = on_message
cliente.reconnect_delay_set(1, 30)
cliente.connect_async(os.environ.get("MQTT_HOST", "mosquitto"), 1883, 30)
cliente.loop_forever(retry_first_connection=True)
