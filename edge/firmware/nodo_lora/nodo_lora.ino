/*
 * AgriSmart · Nodo de campo LoRa (ESP32 + SX1276, 915 MHz)
 * ---------------------------------------------------------
 * Lee humedad del suelo (sensor capacitivo), temperatura del suelo (DS18B20) y
 * temperatura/humedad del aire (SHT31) y envía un paquete LoRa con número de secuencia.
 * El mismo nodo se usa en las tres arquitecturas: la diferencia está en el gateway.
 *
 * Placa de referencia: TTGO LoRa32 / Heltec WiFi LoRa 32 (ajustar pines si es otra).
 * Bibliotecas (Arduino IDE → Gestor de bibliotecas):
 *   - LoRa (Sandeep Mistry)
 *   - Adafruit SHT31 Library
 *   - OneWire, DallasTemperature
 *
 * Formato del paquete (texto, sin JSON para ahorrar tiempo en el aire):
 *   <nodo>,<seq>,<hum_suelo_%>,<temp_suelo_C>,<temp_aire_C>,<hum_aire_%>
 */

#include <SPI.h>
#include <LoRa.h>
#include <Wire.h>
#include <Adafruit_SHT31.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <Preferences.h>

// ---------- Configuración ----------
#define NODO_ID          "n01"       // único por placa: n01, n02, ...
#define FRECUENCIA       915E6
#define FACTOR_DISP      9           // SF9: buen equilibrio alcance/tiempo en el aire
#define ANCHO_BANDA      125E3
#define PALABRA_SYNC     0x34        // misma en nodos y gateway
#define INTERVALO_MS     30000UL     // periodo de muestreo en campo

// Pines TTGO LoRa32 v2 (ajustar según la placa)
#define LORA_SCK   5
#define LORA_MISO  19
#define LORA_MOSI  27
#define LORA_SS    18
#define LORA_RST   14
#define LORA_DIO0  26
#define PIN_HUMEDAD_SUELO 36         // ADC1 (no usar ADC2 con WiFi)
#define PIN_DS18B20       4

// Calibración del sensor capacitivo (medir en aire seco y en agua)
#define ADC_SECO   3200
#define ADC_AGUA   1350

Adafruit_SHT31 sht31;
OneWire oneWire(PIN_DS18B20);
DallasTemperature ds18b20(&oneWire);
Preferences prefs;
uint32_t seq = 0;

float humedadSuelo() {
  long suma = 0;
  for (int i = 0; i < 10; i++) { suma += analogRead(PIN_HUMEDAD_SUELO); delay(5); }
  float adc = suma / 10.0;
  float pct = 100.0 * (ADC_SECO - adc) / (ADC_SECO - ADC_AGUA);
  return constrain(pct, 0, 100);
}

void setup() {
  Serial.begin(115200);
  prefs.begin("agrismart", false);
  seq = prefs.getUInt("seq", 0);       // la secuencia sobrevive a reinicios

  Wire.begin();
  if (!sht31.begin(0x44)) Serial.println("SHT31 no encontrado");
  ds18b20.begin();

  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_SS);
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);
  while (!LoRa.begin(FRECUENCIA)) { Serial.println("LoRa no inicia"); delay(1000); }
  LoRa.setSpreadingFactor(FACTOR_DISP);
  LoRa.setSignalBandwidth(ANCHO_BANDA);
  LoRa.setSyncWord(PALABRA_SYNC);
  LoRa.enableCrc();
  Serial.printf("Nodo %s listo, seq=%u\n", NODO_ID, seq);
}

void loop() {
  ds18b20.requestTemperatures();
  float tSuelo = ds18b20.getTempCByIndex(0);
  float tAire = sht31.readTemperature();
  float hAire = sht31.readHumidity();
  float hSuelo = humedadSuelo();

  seq++;
  prefs.putUInt("seq", seq);

  char paquete[96];
  snprintf(paquete, sizeof(paquete), "%s,%lu,%.1f,%.2f,%.2f,%.1f",
           NODO_ID, (unsigned long)seq, hSuelo, tSuelo, tAire, hAire);
  LoRa.beginPacket();
  LoRa.print(paquete);
  LoRa.endPacket();
  Serial.println(paquete);

  delay(INTERVALO_MS);
}
