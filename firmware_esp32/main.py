import json
import time
import dht
import uos
from machine import ADC, Pin

NODO_ID = "esp32-01"
INTERVALO_S = 5

# Pines configurados para los 4 sensores de AgriSmart
PIN_FC28_ADC = 32       # Humedad de suelo (FC-28 / YL-69 -> A0)
PIN_PH_ADC = 33         # pH del suelo (PH-4502C -> Po)
PIN_MAX_SCK = 18        # Termocupla Tipo K (MAX6675 -> SCK)
PIN_MAX_CS = 5          # Termocupla Tipo K (MAX6675 -> CS)
PIN_MAX_SO = 19         # Termocupla Tipo K (MAX6675 -> SO)
PIN_DHT11 = 4           # Temperatura y humedad de aire (DHT11 -> DATA)
PIN_LED = 2             # LED integrado de estado

# Calibracion base (ajustable segun medicion real en campo)
ADC_SECO_MV = 3000.0
ADC_MOJADO_MV = 1100.0

# Valores base en espera mientras un sensor fisico aun no esta cableado
BASE_STANDBY = {
    "humedad_suelo": 42.0,
    "temperatura_suelo": 16.5,
    "temperatura_aire": 19.0,
    "humedad_aire": 64.0,
    "ph": 6.8,
    "bateria_v": 3.30,
}

led = Pin(PIN_LED, Pin.OUT)
dht_sensor = dht.DHT11(Pin(PIN_DHT11))

max_sck = Pin(PIN_MAX_SCK, Pin.OUT, value=0)
max_cs = Pin(PIN_MAX_CS, Pin.OUT, value=1)
max_so = Pin(PIN_MAX_SO, Pin.IN, Pin.PULL_UP)


def cargar_secuencia():
    try:
        with open("/seq.txt", "r") as f:
            return int(f.read().strip())
    except Exception:
        return 0


def guardar_secuencia(seq):
    try:
        with open("/seq.txt", "w") as f:
            f.write(str(seq))
    except Exception:
        pass


def leer_adc_mv(pin_num):
    """Detecta si hay un sensor conectado comparando pull-down vs pull-up, y luego lee sin pull."""
    p = Pin(pin_num, Pin.IN, Pin.PULL_DOWN)
    adc = ADC(p)
    adc.atten(ADC.ATTN_11DB)

    p.init(Pin.IN, Pin.PULL_DOWN)
    time.sleep_ms(5)
    mv_down = adc.read_uv() // 1000

    p.init(Pin.IN, Pin.PULL_UP)
    time.sleep_ms(5)
    mv_up = adc.read_uv() // 1000

    if abs(mv_up - mv_down) > 1200:
        p.init(Pin.IN, Pin.PULL_DOWN)
        return None

    p.init(Pin.IN, None)
    time.sleep_ms(5)
    total = 0
    muestras = 8
    for _ in range(muestras):
        total += adc.read_uv() // 1000
        time.sleep_ms(2)
    return total / muestras


def leer_fc28():
    mv = leer_adc_mv(PIN_FC28_ADC)
    if mv is not None:
        hum = (ADC_SECO_MV - mv) * 100.0 / (ADC_SECO_MV - ADC_MOJADO_MV)
        hum = max(0.0, min(100.0, hum))
        return round(hum, 1), True, round(mv, 1)
    return BASE_STANDBY["humedad_suelo"], False, 0.0


def leer_ph():
    mv = leer_adc_mv(PIN_PH_ADC)
    if mv is not None:
        ph = 7.0 + (1650.0 - mv) / 180.0
        ph = max(0.0, min(14.0, ph))
        return round(ph, 2), True, round(mv, 1)
    return BASE_STANDBY["ph"], False, 0.0


def leer_max6675():
    """Lee 16 bits del modulo MAX6675 (termocupla Tipo K)."""
    max_cs.value(0)
    time.sleep_us(2)
    raw = 0
    for _ in range(16):
        max_sck.value(1)
        time.sleep_us(2)
        raw = (raw << 1) | max_so.value()
        max_sck.value(0)
        time.sleep_us(2)
    max_cs.value(1)

    if raw in (0x0000, 0xFFFF):
        return BASE_STANDBY["temperatura_suelo"], False
    if raw & 0x04:  # Bit D2 = termocupla abierta / desconectada
        return BASE_STANDBY["temperatura_suelo"], False
    temp_c = ((raw >> 3) & 0x0FFF) * 0.25
    if 0.0 < temp_c < 100.0:
        return round(temp_c, 2), True
    return BASE_STANDBY["temperatura_suelo"], False


def leer_dht11():
    try:
        dht_sensor.measure()
        t = float(dht_sensor.temperature())
        h = float(dht_sensor.humidity())
        if -20.0 <= t <= 80.0 and 0.0 <= h <= 100.0:
            return round(t, 1), round(h, 1), True
    except OSError:
        pass
    except Exception:
        pass
    return BASE_STANDBY["temperatura_aire"], BASE_STANDBY["humedad_aire"], False


def cargar_wifi_cfg():
    try:
        if "wifi.json" in uos.listdir("/"):
            with open("/wifi.json", "r") as f:
                return json.load(f)
    except Exception:
        pass
    return None


def intentar_wifi_post(cfg, lectura):
    if not cfg:
        return
    try:
        import network
        import urequests

        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        if not wlan.isconnected():
            wlan.connect(cfg["ssid"], cfg.get("password", ""))
            t0 = time.ticks_ms()
            while not wlan.isconnected() and time.ticks_diff(time.ticks_ms(), t0) < 6000:
                time.sleep_ms(200)
        if not wlan.isconnected():
            return

        # Hora UTC aproximada por NTP si esta disponible; si no, omite para que Fog asigne hora
        payload = {
            "origen": "esp32-wifi",
            "lecturas": [lectura],
        }
        if "medido_en" not in lectura:
            try:
                import ntptime
                ntptime.settime()
            except Exception:
                pass
            yr = time.gmtime()[0]
            if yr >= 2024:
                tm = time.gmtime()
                lectura["medido_en"] = "{:04d}-{:02d}-{:02d}T{:02d}:{:02d}:{:02d}Z".format(
                    tm[0], tm[1], tm[2], tm[3], tm[4], tm[5]
                )
            else:
                return
        url = cfg.get("url_fog", "http://172.16.40.249/v1/lecturas")
        r = urequests.post(url, json=payload, timeout=5)
        r.close()
    except Exception:
        pass


def main():
    seq = cargar_secuencia()
    wifi_cfg = cargar_wifi_cfg()
    while True:
        led.value(1)
        seq += 1
        hum_suelo, ok_fc28, _mv_fc28 = leer_fc28()
        ph_val, ok_ph, _mv_ph = leer_ph()
        temp_suelo, ok_max = leer_max6675()
        temp_aire, hum_aire, ok_dht = leer_dht11()

        lectura = {
            "nodo_id": NODO_ID,
            "secuencia": seq,
            "humedad_suelo": hum_suelo,
            "temperatura_suelo": temp_suelo,
            "temperatura_aire": temp_aire,
            "humedad_aire": hum_aire,
            "ph": ph_val,
            "bateria_v": BASE_STANDBY["bateria_v"],
            "sensores_fisicos": {
                "fc28_humedad_suelo": ok_fc28,
                "max6675_temp_suelo": ok_max,
                "dht11_aire": ok_dht,
                "ph4502c_ph": ok_ph,
            },
        }
        guardar_secuencia(seq)
        print("AGRISMART_JSON:" + json.dumps(lectura))
        if wifi_cfg:
            intentar_wifi_post(wifi_cfg, dict(lectura))
        led.value(0)
        time.sleep(INTERVALO_S)


if __name__ == "__main__":
    main()
