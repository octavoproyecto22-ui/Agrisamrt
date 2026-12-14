// Configuración del gateway. Completar antes de compilar; no subir credenciales reales al repositorio.
#pragma once

// 0 = cloud o fog (sin almacenamiento persistente: si no hay conexión, la lectura se pierde)
// 1 = híbrida (store-and-forward en LittleFS, se borra solo tras PUBACK)
#define MODO_HIBRIDO 0

#define WIFI_SSID     "RED_DE_CAMPO"
#define WIFI_CLAVE    "cambiar"

// cloud: IP elástica de la instancia EC2 · fog/híbrida: IP del servidor HP
#define MQTT_HOST     "192.168.1.10"
#define MQTT_PUERTO   1883
#define MQTT_USUARIO  "agrismart"     // los mismos que MQTT_USUARIO / MQTT_CLAVE del servidor
#define MQTT_CLAVE    "cambiar"
#define CORRIDA       "campo-001"     // identificador de la corrida o visita de campo

#define FRECUENCIA    915E6
#define FACTOR_DISP   9
#define ANCHO_BANDA   125E3
#define PALABRA_SYNC  0x34
