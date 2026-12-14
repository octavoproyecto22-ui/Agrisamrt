# Diseño de las tres arquitecturas AgriSmart

El mismo sistema (sensores LoRa → gateway → broker MQTT → ingesta → servicio de
delimitación) se despliega en tres arquitecturas. Todo lo que no define a la arquitectura
se configura igual en las tres.

## 1. Qué es igual y qué cambia

| Igual en las tres | Cambia entre arquitecturas |
|---|---|
| Imagen del servicio `agrismart/servicio-zonas:1.0.0` | Dónde se procesa (EC2 o servidor HP) |
| Imagen de la ingesta `agrismart/ingesta:1.0.0` | Si el gateway guarda las lecturas cuando no hay red |
| Broker Mosquitto 2.0.20 con la misma configuración | Si hay respaldo en la nube (S3) |
| Formato de mensaje, tópico y QoS 1 | Distancia de red hasta el procesamiento |
| CPU y memoria de cada contenedor | Modelo de costo (por hora o servidor propio) |
| Parámetros MQTT y del gateway | |

Los valores comunes viven solo en `deploy/comun.env` y `deploy/base.yml`; cada arquitectura
aporta su archivo `deploy/arquitecturas/<arq>.env` (y la Híbrida, `deploy/hibrida.yml`).
`herramientas/verificar_configuracion.py` comprueba que no haya otras diferencias.

## 2. Flujo común

```
Nodo LoRa (ESP32) ──LoRa 915 MHz──▶ Gateway ESP32 ══ enlace rural ══▶ Broker MQTT ─▶ Ingesta (SQLite)
                                                                                 Usuario ─▶ Servicio de delimitación
```

## 3. Cloud

```mermaid
flowchart LR
  N[Nodos LoRa] -->|LoRa| G[Gateway ESP32<br/>sin almacenamiento]
  subgraph AWS [AWS EC2]
    M[Mosquitto] --> I[Ingesta + SQLite]
    S[Servicio de delimitación]
  end
  G == internet ==> M
  U[Técnico / app] -->|HTTP| S
```

Todo el sistema corre en una instancia EC2. Si el enlace cae, las lecturas generadas mientras
el gateway está desconectado se pierden.

## 4. Fog

```mermaid
flowchart LR
  N[Nodos LoRa] -->|LoRa| G[Gateway ESP32<br/>sin almacenamiento]
  subgraph HP [Servidor HP local]
    M[Mosquitto] --> I[Ingesta + SQLite]
    S[Servicio de delimitación]
  end
  G == enlace rural ==> M
  U[Técnico / app] -->|HTTP| S
```

El mismo sistema corre en el servidor HP local, sin nube.

## 5. Híbrida edge–fog–cloud

```mermaid
flowchart LR
  N[Nodos LoRa] -->|LoRa| G[Gateway ESP32<br/>store-and-forward LittleFS]
  subgraph HP [Servidor HP · fog]
    M[Mosquitto] --> I[Ingesta + SQLite]
    I --> O[Sincronizador]
    S[Servicio de delimitación]
  end
  G == enlace rural ==> M
  O -. lotes JSONL.gz, reintentos .-> S3[(AWS S3 · cloud)]
  U[Técnico / app] -->|HTTP| S
```

- **Edge:** el gateway guarda cada lectura y la borra solo cuando el broker confirma que la
  recibió; al volver la red la reenvía en orden. La ingesta descarta duplicados por
  `(corrida, nodo, seq)`.
- **Fog:** broker, ingesta y servicio en el servidor HP.
- **Cloud:** el sincronizador sube a S3 lo que aún no está respaldado y reintenta si la nube no
  responde.

## 6. Decisiones de diseño

| Decisión | Motivo |
|---|---|
| Un solo servicio con versión fija (1.0.0) | Las tres arquitecturas ejecutan exactamente el mismo código |
| k-means con restricciones de tamaño, determinista y con hash del resultado | Se puede comprobar que las tres dan las mismas zonas |
| MQTT QoS 1 en las tres; almacenamiento persistente solo en el gateway de la Híbrida | Es lo que distingue a la Híbrida en el edge |
| Deduplicación en la ingesta | Los reenvíos no se cuentan dos veces |
| Respaldo a S3 en lotes comprimidos | La operación local no depende de la nube |
| Prometheus + cAdvisor | CPU y memoria por contenedor sin tocar el servicio |
| EC2 no burstable (familia m o c) | Las instancias t3 dependen de créditos de CPU y alteran la latencia |
| Tailscale para administrar los servidores | Acceso remoto sin abrir SSH a internet |
