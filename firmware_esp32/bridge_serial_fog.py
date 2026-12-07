"""Puente USB-Serial (ESP32) -> Servidor Fog AgriSmart (172.16.40.249)."""
import json
import logging
import os
import time
from datetime import datetime, timezone

import httpx
import serial

SERIAL_PORT = os.getenv("SERIAL_PORT", "/dev/ttyUSB0")
BAUD_RATE = int(os.getenv("BAUD_RATE", "115200"))
FOG_URL = os.getenv("FOG_URL", "http://172.16.40.249/v1/lecturas")
PREFIJO = "AGRISMART_JSON:"

logging.basicConfig(level=logging.INFO, format="%(asctime)s esp32-bridge %(levelname)s %(message)s")
log = logging.getLogger("esp32-bridge")


def procesar_linea(linea: str, client: httpx.Client) -> None:
    if not linea.startswith(PREFIJO):
        return
    crudo = linea[len(PREFIJO):].strip()
    try:
        dato = json.loads(crudo)
    except json.JSONDecodeError as e:
        log.warning("JSON invalido desde ESP32: %s (%s)", crudo, e)
        return

    sensores_fisicos = dato.pop("sensores_fisicos", None)
    dato.setdefault("medido_en", datetime.now(timezone.utc).isoformat())

    payload = {"origen": "esp32-usb", "lecturas": [dato]}
    try:
        r = client.post(FOG_URL, json=payload, timeout=10)
        r.raise_for_status()
        log.info(
            "Enviado seq=%s nodo=%s sensores=%s -> %s",
            dato.get("secuencia"),
            dato.get("nodo_id"),
            sensores_fisicos,
            r.json(),
        )
    except Exception as e:
        log.warning("Error enviando al servidor Fog (%s): %s", FOG_URL, e)


def main() -> None:
    log.info("Iniciando puente ESP32 (%s @ %d) -> %s", SERIAL_PORT, BAUD_RATE, FOG_URL)
    with httpx.Client() as client:
        while True:
            try:
                ser = serial.Serial()
                ser.port = SERIAL_PORT
                ser.baudrate = BAUD_RATE
                ser.timeout = 2
                ser.dtr = False
                ser.rts = False
                ser.open()
                with ser:
                    log.info("Puerto serie %s conectado", SERIAL_PORT)
                    while True:
                        raw = ser.readline()
                        if not raw:
                            continue
                        linea = raw.decode("utf-8", errors="ignore").strip()
                        if linea:
                            procesar_linea(linea, client)
            except serial.SerialException as e:
                log.warning("Esperando puerto %s (%s); reintento en 2 s", SERIAL_PORT, e)
                time.sleep(2)
            except Exception as e:
                log.exception("Error inesperado en puente: %s", e)
                time.sleep(2)


if __name__ == "__main__":
    main()
