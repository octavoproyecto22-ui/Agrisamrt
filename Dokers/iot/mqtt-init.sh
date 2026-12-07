#!/bin/sh
set -eu
umask 077
if [ -s /auth/passwd ]; then
  # Reutilizar las claves del volumen al reiniciar la misma instalacion.
  chown mosquitto:mosquitto /auth/passwd
  chmod 640 /auth/passwd
  exit 0
fi
mosquitto_passwd -b -c /auth/passwd chirpstack "$MQTT_PASS_CHIRPSTACK"
mosquitto_passwd -b /auth/passwd gwbridge "$MQTT_PASS_GWBRIDGE"
mosquitto_passwd -b /auth/passwd adapter "$MQTT_PASS_ADAPTER"
mosquitto_passwd -b /auth/passwd ingest "$MQTT_PASS_INGEST"
mosquitto_passwd -b /auth/passwd simulador "$MQTT_PASS_SIMULADOR"
chown mosquitto:mosquitto /auth/passwd
chmod 640 /auth/passwd
