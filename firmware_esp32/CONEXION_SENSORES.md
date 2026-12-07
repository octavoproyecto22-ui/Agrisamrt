# Conexión de Sensores al ESP32 (`esp32-01`)

El ESP32 (`ESP32-D0WD-V3`) ya tiene cargado el firmware AgriSmart en MicroPython (`/main.py`) y detecta automáticamente cada sensor en cuanto lo conectas (mientras un canal esté libre, permanece en modo espera sin bloquear los demás sensores).

## Tabla de Pines

| Sensor | Pin del módulo | Pin del ESP32 | Variable en la App |
|---|---|---|---|
| **FC-28 / YL-69** (Humedad de suelo) | `VCC` | `3V3` | — |
| | `GND` | `GND` | — |
| | `A0` | **`GPIO 32`** | `humedad_suelo` (`%`) |
| **PH-4502C + Sonda BNC** (pH del suelo) | `V+` | `VIN` (5V) o `3V3` | — |
| | `G` | `GND` | — |
| | `Po` | **`GPIO 33`** | `ph` (`0 - 14`) |
| **MAX6675 / HW-550 + Termocupla Tipo K** (Temp. suelo) | `VCC` | `3V3` | — |
| | `GND` | `GND` | — |
| | `SCK` | **`GPIO 18`** | `temperatura_suelo` (`°C`) |
| | `CS` | **`GPIO 5`** | — |
| | `SO` | **`GPIO 19`** | — |
| **DHT11** (Temp. y humedad del aire) | `VCC` (`+`) | `3V3` | — |
| | `GND` (`-`) | `GND` | — |
| | `DATA` (`OUT`/`S`) | **`GPIO 4`** | `temperatura_aire` (`°C`), `humedad_aire` (`%`) |

> **Nota sobre alimentación del PH-4502C**: Si alimentas el módulo PH-4502C con `VIN` (5V), verifica el potenciómetro de offset/ganancia para que la salida `Po` no supere `3.3V` en el pin `GPIO 33` (o usa un divisor resistivo).

## Cómo funciona la recepción hacia la App
1. El ESP32 envía cada **5 segundos** por USB (`/dev/ttyUSB0`, 115200 baudios) el JSON con prefijo `AGRISMART_JSON:`.
2. El contenedor puente `agrismart-esp32-bridge` lee `/dev/ttyUSB0` y reenvía cada lectura mediante `POST http://172.16.40.249/v1/lecturas`.
3. La app móvil sincroniza automáticamente las lecturas desde `http://172.16.40.249/v1/sync/lecturas` y muestra el nodo `esp32-01` en la pestaña **Sensores**.
