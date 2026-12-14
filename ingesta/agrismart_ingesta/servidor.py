"""Servicio de ingesta: suscriptor MQTT + API de consulta para medir la pérdida de datos.

Variables de entorno:
    ARQUITECTURA   cloud | fog | hibrida (solo etiqueta)
    MQTT_HOST      broker (por defecto: mosquitto)
    MQTT_PORT      1883
    MQTT_TOPIC     agrismart/+/lecturas
    DB_PATH        /datos/lecturas.db
"""

from __future__ import annotations

import csv
import io
import json
import logging
import os
import threading

import paho.mqtt.client as mqtt
from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest

from .almacen import Almacen, ahora_ms

log = logging.getLogger("ingesta")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

ARQUITECTURA = os.getenv("ARQUITECTURA", "desconocida")
MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_TOPIC = os.getenv("MQTT_TOPIC", "agrismart/+/lecturas")
DB_PATH = os.getenv("DB_PATH", "/datos/lecturas.db")
MQTT_KEEPALIVE_S = int(os.getenv("MQTT_KEEPALIVE_S", "15"))
MQTT_QOS = int(os.getenv("MQTT_QOS", "1"))
MQTT_USUARIO = os.getenv("MQTT_USUARIO")
MQTT_CLAVE = os.getenv("MQTT_CLAVE")

RECIBIDAS = Counter("ingesta_mensajes_total", "Mensajes MQTT recibidos", ["arquitectura", "tipo"])
RETARDO = Gauge("ingesta_ultimo_retardo_ms", "Retardo origen→ingesta del último mensaje", ["arquitectura"])
PENDIENTES = Gauge("ingesta_pendientes_sync", "Lecturas aún no sincronizadas con la nube", ["arquitectura"])

almacen = Almacen(DB_PATH)
app = FastAPI(title="AgriSmart · Ingesta de lecturas")


def procesar(payload: bytes) -> str:
    """Valida y guarda un mensaje. Devuelve 'nuevo', 'duplicado' o 'invalido'."""
    t = ahora_ms()
    try:
        lectura = json.loads(payload)
        nuevo = almacen.insertar(lectura, ts_recepcion_ms=t)
    except (ValueError, KeyError, TypeError):
        RECIBIDAS.labels(ARQUITECTURA, "invalido").inc()
        return "invalido"
    tipo = "nuevo" if nuevo else "duplicado"
    RECIBIDAS.labels(ARQUITECTURA, tipo).inc()
    RETARDO.labels(ARQUITECTURA).set(t - int(lectura["ts"]))
    return tipo


def _al_conectar(cliente, _userdata, _flags, rc, _props=None):
    log.info("Conectado a MQTT %s:%s (rc=%s); suscrito a %s", MQTT_HOST, MQTT_PORT, rc, MQTT_TOPIC)
    cliente.subscribe(MQTT_TOPIC, qos=MQTT_QOS)


def _al_mensaje(_cliente, _userdata, msg):
    procesar(msg.payload)


def iniciar_mqtt() -> mqtt.Client:
    cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"ingesta-{ARQUITECTURA}",
                          clean_session=False)
    if MQTT_USUARIO:
        cliente.username_pw_set(MQTT_USUARIO, MQTT_CLAVE)
    cliente.on_connect = _al_conectar
    cliente.on_message = _al_mensaje
    cliente.reconnect_delay_set(min_delay=1, max_delay=5)
    cliente.connect_async(MQTT_HOST, MQTT_PORT, keepalive=MQTT_KEEPALIVE_S)
    cliente.loop_start()
    return cliente


@app.on_event("startup")
def _inicio():
    if os.getenv("INGESTA_SIN_MQTT") != "1":
        threading.Thread(target=iniciar_mqtt, daemon=True).start()


@app.get("/salud")
def salud():
    return {"estado": "ok", "arquitectura": ARQUITECTURA}


@app.get("/corridas/{corrida}/resumen")
def resumen(corrida: str):
    return almacen.resumen_corrida(corrida)


@app.get("/corridas/{corrida}/exportar")
def exportar(corrida: str):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["nodo", "seq", "ts_origen_ms", "ts_recepcion_ms"])
    w.writerows(almacen.exportar_corrida(corrida))
    return Response(buf.getvalue(), media_type="text/csv")


@app.get("/metrics")
def metricas():
    PENDIENTES.labels(ARQUITECTURA).set(almacen.contar_pendientes())
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
