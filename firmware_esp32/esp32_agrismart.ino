/*
 * AgriSmart - Firmware ESP32 (Arduino IDE equivalente al firmware MicroPython)
 *
 * Conexiones de los 4 sensores:
 *  - FC-28 / YL-69 (Humedad de suelo): A0 -> GPIO 32, VCC -> 3V3, GND -> GND
 *  - PH-4502C (pH del suelo):          Po -> GPIO 33, V+  -> VIN/3V3, G -> GND
 *  - MAX6675 / HW-550 (Temp. suelo):   SCK -> GPIO 18, CS -> GPIO 5, SO -> GPIO 19, VCC -> 3V3, GND -> GND
 *  - DHT11 (Temp. y humedad aire):     DATA -> GPIO 4, VCC -> 3V3, GND -> GND
 *
 * Librerias requeridas en Arduino IDE:
 *  - DHT sensor library (Adafruit)
 *  - max6675 (Adafruit)
 *  - ArduinoJson (v7)
 */

#include <Arduino.h>
#include <DHT.h>
#include <max6675.h>

#define NODO_ID "esp32-01"
#define INTERVALO_MS 5000

#define PIN_FC28_ADC 32
#define PIN_PH_ADC   33
#define PIN_MAX_SCK  18
#define PIN_MAX_CS   5
#define PIN_MAX_SO   19
#define PIN_DHT11    4
#define PIN_LED      2

#define ADC_SECO_MV   3000.0f
#define ADC_MOJADO_MV 1100.0f

DHT dht(PIN_DHT11, DHT11);
MAX6675 termocupla(PIN_MAX_SCK, PIN_MAX_CS, PIN_MAX_SO);

unsigned long secuencia = 0;

bool leerAdcMv(int pin, float &mvOut) {
  pinMode(pin, INPUT_PULLDOWN);
  delay(5);
  float mvDown = analogReadMilliVolts(pin);
  pinMode(pin, INPUT_PULLUP);
  delay(5);
  float mvUp = analogReadMilliVolts(pin);
  if (fabsf(mvUp - mvDown) > 1200.0f) {
    pinMode(pin, INPUT_PULLDOWN);
    return false;
  }
  pinMode(pin, INPUT);
  delay(5);
  long suma = 0;
  for (int i = 0; i < 8; i++) {
    suma += analogReadMilliVolts(pin);
    delay(2);
  }
  mvOut = suma / 8.0f;
  return true;
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  analogReadResolution(12);
  dht.begin();
}

void loop() {
  digitalWrite(PIN_LED, HIGH);
  secuencia++;

  // 1. FC-28 Humedad de suelo
  float mvFc28 = 0.0f;
  bool okFc28 = leerAdcMv(PIN_FC28_ADC, mvFc28);
  float humSuelo = 42.0f;
  if (okFc28) {
    humSuelo = (ADC_SECO_MV - mvFc28) * 100.0f / (ADC_SECO_MV - ADC_MOJADO_MV);
    humSuelo = constrain(humSuelo, 0.0f, 100.0f);
  }

  // 2. PH-4502C pH suelo
  float mvPh = 0.0f;
  bool okPh = leerAdcMv(PIN_PH_ADC, mvPh);
  float phVal = 6.8f;
  if (okPh) {
    phVal = constrain(7.0f + (1650.0f - mvPh) / 180.0f, 0.0f, 14.0f);
  }

  // 3. MAX6675 Termocupla Tipo K (Temp. suelo)
  double tSueloRaw = termocupla.readCelsius();
  bool okMax = (!isnan(tSueloRaw) && tSueloRaw > 0.0 && tSueloRaw < 100.0);
  float tempSuelo = okMax ? (float)tSueloRaw : 16.5f;

  // 4. DHT11 Aire
  float tAireRaw = dht.readTemperature();
  float hAireRaw = dht.readHumidity();
  bool okDht = (!isnan(tAireRaw) && !isnan(hAireRaw));
  float tempAire = okDht ? tAireRaw : 19.0f;
  float humAire = okDht ? hAireRaw : 64.0f;

  Serial.print("AGRISMART_JSON:{\"nodo_id\":\"");
  Serial.print(NODO_ID);
  Serial.print("\",\"secuencia\":");
  Serial.print(secuencia);
  Serial.print(",\"humedad_suelo\":");
  Serial.print(humSuelo, 1);
  Serial.print(",\"temperatura_suelo\":");
  Serial.print(tempSuelo, 2);
  Serial.print(",\"temperatura_aire\":");
  Serial.print(tempAire, 1);
  Serial.print(",\"humedad_aire\":");
  Serial.print(humAire, 1);
  Serial.print(",\"ph\":");
  Serial.print(phVal, 2);
  Serial.print(",\"bateria_v\":3.3,\"sensores_fisicos\":{\"fc28_humedad_suelo\":");
  Serial.print(okFc28 ? "true" : "false");
  Serial.print(",\"max6675_temp_suelo\":");
  Serial.print(okMax ? "true" : "false");
  Serial.print(",\"dht11_aire\":");
  Serial.print(okDht ? "true" : "false");
  Serial.print(",\"ph4502c_ph\":");
  Serial.print(okPh ? "true" : "false");
  Serial.println("}}");

  digitalWrite(PIN_LED, LOW);
  delay(INTERVALO_MS);
}
