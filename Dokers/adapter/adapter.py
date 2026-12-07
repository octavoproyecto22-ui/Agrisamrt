"""Adaptador ChirpStack -> contrato AgriSmart.
Lee application/+/device/+/event/up y publica en agrismart/lecturas/<devEui>
con el JSON que espera ingest/ingest.py."""
import json
import logging
import os
import re
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

log = logging.getLogger("adapter")
HOST = os.environ.get("MQTT_HOST", "mosquitto")
PORT = int(os.environ.get("MQTT_PORT", "1883"))
USER = os.environ["MQTT_USER"]
PASS = os.environ["MQTT_PASS"]
CAMPOS = ("humedad_suelo", "temperatura_suelo", "temperatura_aire", "humedad_aire", "bateria_v")


def parse_ts(texto):
    # ChirpStack da nanosegundos; datetime acepta hasta microsegundos
    texto = re.sub(r"(\.\d{6})\d+", r"\1", texto).replace("Z", "+00:00")
    return datetime.fromisoformat(texto).astimezone(timezone.utc)


def a_lectura(evento):
    objeto = evento.get("object") or {}
    if not objeto:
        return None
    t = parse_ts(evento["time"])
    rx = (evento.get("rxInfo") or [{}])[0]
    lectura = {
        "nodo_id": evento["deviceInfo"]["devEui"],
        # fCnt vuelve a 0 en cada re-join (OTAA) y chocaria con filas viejas.
        # Los milisegundos del evento son crecientes y siguen siendo idempotentes al reenviar.
        "secuencia": int(t.timestamp() * 1000),
        "medido_en": t.isoformat(),
        "rssi": rx.get("rssi"),
    }
    for campo in CAMPOS:
        lectura[campo] = objeto.get(campo)
    return lectura


def on_connect(cli, _userdata, _flags, rc, _props=None):
    if rc.is_failure:
        log.error("MQTT rechazo la conexion: %s", rc)
        return
    cli.subscribe("application/+/device/+/event/up", qos=1)
    log.info("conectado y suscrito")


def on_message(cli, _userdata, msg):
    try:
        lectura = a_lectura(json.loads(msg.payload))
    except Exception:
        log.exception("evento ilegible en %s", msg.topic)
        return
    if lectura is None:
        log.warning("uplink sin 'object' en %s (falta el codec del device profile)", msg.topic)
        return
    cli.publish("agrismart/lecturas/" + lectura["nodo_id"], json.dumps(lectura), qos=1)
    log.info("reenviado %s #%s", lectura["nodo_id"], lectura["secuencia"])


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="agrismart-adapter", clean_session=False)
    cli.username_pw_set(USER, PASS)
    cli.on_connect = on_connect
    cli.on_message = on_message
    cli.reconnect_delay_set(min_delay=1, max_delay=30)
    cli.connect(HOST, PORT, keepalive=30)
    cli.loop_forever(retry_first_connection=True)


if __name__ == "__main__":
    main()
