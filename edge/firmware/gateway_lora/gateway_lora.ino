/*
 * AgriSmart · Gateway LoRa → MQTT (ESP32 + SX1276, 915 MHz)
 * ----------------------------------------------------------
 * Recibe los paquetes de los nodos, les agrega la marca de tiempo (NTP) y los publica
 * por MQTT con QoS 1 en  agrismart/<corrida>/lecturas  con el mismo JSON que usa el
 * simulador de laboratorio (edge/simulador/gateway_sim.py).
 *
 *   MODO_HIBRIDO 0 (cloud / fog): si no hay conexión con el broker, la lectura se pierde.
 *   MODO_HIBRIDO 1 (híbrida):     store-and-forward. Cada lectura se agrega a /cola.txt en
 *                                  LittleFS; se publica en orden y el cursor avanza solo
 *                                  cuando llega el PUBACK. Sobrevive a cortes y reinicios.
 *
 * Bibliotecas:
 *   - LoRa (Sandeep Mistry)
 *   - AsyncMqttClient (marvinroger) + AsyncTCP (me-no-dev)  → QoS 1 con confirmación
 *   - LittleFS (incluida en el core ESP32 ≥ 2.0)
 */

#include <WiFi.h>
#include <SPI.h>
#include <LoRa.h>
#include <AsyncMqttClient.h>
#include <LittleFS.h>
#include <time.h>
#include "config.h"

#define LORA_SCK 5
#define LORA_MISO 19
#define LORA_MOSI 27
#define LORA_SS 18
#define LORA_RST 14
#define LORA_DIO0 26

#define RUTA_COLA   "/cola.txt"
#define RUTA_CURSOR "/cursor.txt"

AsyncMqttClient mqtt;
TimerHandle_t temporizadorMqtt, temporizadorWifi;
volatile bool mqttConectado = false;

String topico = String("agrismart/") + CORRIDA + "/lecturas";
uint32_t perdidas = 0, publicadas = 0;

// Estado del envío store-and-forward (ventana de 1 mensaje: conserva el orden)
uint16_t idEnVuelo = 0;               // id MQTT del mensaje en vuelo (0 = ninguno)
volatile uint16_t ultimoAck = 0;      // lo escribe el callback; lo procesa loop()
uint32_t enVueloDesde = 0;
size_t cursorCola = 0;                // bytes de /cola.txt ya confirmados
size_t finEnVuelo = 0;                // posición final de la línea en vuelo
#define TIMEOUT_ACK_MS 15000

uint64_t ahoraMs() {
  struct timeval tv; gettimeofday(&tv, nullptr);
  return (uint64_t)tv.tv_sec * 1000ULL + tv.tv_usec / 1000;
}

// ---------- Conexión ----------
void conectarWifi() { WiFi.begin(WIFI_SSID, WIFI_CLAVE); }
void conectarMqtt() { mqtt.connect(); }

void alEventoWifi(WiFiEvent_t evento) {
  switch (evento) {
    case ARDUINO_EVENT_WIFI_STA_GOT_IP:
      configTime(-5 * 3600, 0, "pool.ntp.org", "time.google.com");
      xTimerStart(temporizadorMqtt, 0);
      break;
    case ARDUINO_EVENT_WIFI_STA_DISCONNECTED:
      mqttConectado = false;
      xTimerStop(temporizadorMqtt, 0);
      xTimerStart(temporizadorWifi, 0);
      break;
    default: break;
  }
}

void alConectarMqtt(bool) {
  mqttConectado = true;
  idEnVuelo = 0;               // se reenvía lo que estaba en vuelo (al menos una vez)
  Serial.println("MQTT conectado");
}

void alDesconectarMqtt(AsyncMqttClientDisconnectReason) {
  mqttConectado = false;
  if (WiFi.isConnected()) xTimerStart(temporizadorMqtt, 0);
}

// Corre en la tarea de AsyncTCP: solo registra el ACK; el sistema de archivos se toca en loop().
void alPublicar(uint16_t id) {
  ultimoAck = id;
  publicadas++;
}

// ---------- Mensaje ----------
// "n01,15,32.4,13.10,15.22,71.0"  →  JSON igual al del simulador
bool armarJson(const String &p, char *salida, size_t tam) {
  char nodo[8]; unsigned long seq; float hs, ts, ta, ha;
  if (sscanf(p.c_str(), "%7[^,],%lu,%f,%f,%f,%f", nodo, &seq, &hs, &ts, &ta, &ha) != 6) return false;
  snprintf(salida, tam,
    "{\"corrida\":\"%s\",\"nodo\":\"%s\",\"seq\":%lu,\"ts\":%llu,"
    "\"valores\":{\"humedad\":%.1f,\"temperatura\":%.2f,\"temperatura_aire\":%.2f,\"humedad_aire\":%.1f,"
    "\"rssi\":%d,\"snr\":%.1f}}",
    CORRIDA, nodo, seq, ahoraMs(), hs, ts, ta, ha, LoRa.packetRssi(), LoRa.packetSnr());
  return true;
}

#if MODO_HIBRIDO
void encolar(const char *json) {
  File f = LittleFS.open(RUTA_COLA, "a"); f.println(json); f.close();
}

void vaciarCola() {
  if (idEnVuelo != 0) {
    if (ultimoAck == idEnVuelo) {                 // confirmado: avanza y persiste el cursor
      cursorCola = finEnVuelo;
      File c = LittleFS.open(RUTA_CURSOR, "w"); c.print(cursorCola); c.close();
      idEnVuelo = 0;
    } else if (millis() - enVueloDesde > TIMEOUT_ACK_MS) {
      idEnVuelo = 0;                              // sin ACK: se reenviará la misma línea
    } else {
      return;
    }
  }
  if (!mqttConectado) return;
  File f = LittleFS.open(RUTA_COLA, "r");
  if (!f) return;
  if (cursorCola >= f.size()) {            // todo confirmado: se reinicia la cola
    f.close();
    LittleFS.remove(RUTA_COLA); LittleFS.remove(RUTA_CURSOR);
    cursorCola = 0;
    return;
  }
  f.seek(cursorCola);
  String linea = f.readStringUntil('\n');
  finEnVuelo = f.position();
  f.close();
  linea.trim();
  if (linea.length() == 0) { cursorCola = finEnVuelo; return; }
  uint16_t id = mqtt.publish(topico.c_str(), 1, false, linea.c_str());
  if (id != 0) { idEnVuelo = id; enVueloDesde = millis(); }
}
#endif

void setup() {
  Serial.begin(115200);
#if MODO_HIBRIDO
  if (!LittleFS.begin(true)) Serial.println("Error al montar LittleFS");
  File c = LittleFS.open(RUTA_CURSOR, "r");
  if (c) { cursorCola = c.readString().toInt(); c.close(); }
#endif
  temporizadorMqtt = xTimerCreate("mqtt", pdMS_TO_TICKS(2000), pdFALSE, nullptr,
                                  reinterpret_cast<TimerCallbackFunction_t>(conectarMqtt));
  temporizadorWifi = xTimerCreate("wifi", pdMS_TO_TICKS(2000), pdFALSE, nullptr,
                                  reinterpret_cast<TimerCallbackFunction_t>(conectarWifi));
  WiFi.onEvent(alEventoWifi);
  mqtt.onConnect(alConectarMqtt);
  mqtt.onDisconnect(alDesconectarMqtt);
  mqtt.onPublish(alPublicar);
  mqtt.setServer(MQTT_HOST, MQTT_PUERTO);
  mqtt.setCredentials(MQTT_USUARIO, MQTT_CLAVE);
  mqtt.setClientId("gw-" CORRIDA);
  mqtt.setKeepAlive(10);
  conectarWifi();

  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_SS);
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);
  while (!LoRa.begin(FRECUENCIA)) { Serial.println("LoRa no inicia"); delay(1000); }
  LoRa.setSpreadingFactor(FACTOR_DISP);
  LoRa.setSignalBandwidth(ANCHO_BANDA);
  LoRa.setSyncWord(PALABRA_SYNC);
  LoRa.enableCrc();
  Serial.printf("Gateway listo · modo %s\n", MODO_HIBRIDO ? "HIBRIDO (store-and-forward)" : "sin buffer");
}

void loop() {
  int tam = LoRa.parsePacket();
  if (tam > 0) {
    String paquete;
    while (LoRa.available()) paquete += (char)LoRa.read();
    char json[256];
    if (armarJson(paquete, json, sizeof(json))) {
#if MODO_HIBRIDO
      encolar(json);
#else
      if (!(mqttConectado && mqtt.publish(topico.c_str(), 1, false, json) != 0)) {
        perdidas++;
        Serial.printf("Lectura perdida (sin conexión). Total perdidas: %u\n", perdidas);
      }
#endif
    }
  }
#if MODO_HIBRIDO
  vaciarCola();
#endif
}
