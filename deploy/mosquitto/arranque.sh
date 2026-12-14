#!/bin/sh
# Crea el archivo de contraseñas de Mosquitto con las credenciales del entorno y arranca el broker.
set -e
cp /mosquitto/plantilla/mosquitto.conf /mosquitto/config/mosquitto.conf
mosquitto_passwd -b -c /mosquitto/config/passwd "$MQTT_USUARIO" "$MQTT_CLAVE"
chown mosquitto:mosquitto /mosquitto/config/passwd /mosquitto/data 2>/dev/null || true
chmod 0700 /mosquitto/config/passwd
exec mosquitto -c /mosquitto/config/mosquitto.conf
