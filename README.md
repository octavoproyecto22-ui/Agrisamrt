# AgriSmart · Arquitecturas cloud, fog e híbrida

Sistema AgriSmart de delimitación de zonas de manejo agrícola, desplegado en tres
arquitecturas con la misma configuración:

| Grupo | Arquitectura | Dónde corre |
|---|---|---|
| Grupo 1 | Cloud | Instancia AWS EC2 |
| Grupo 2 | Fog | Servidor HP local |
| Grupo 3 | Híbrida | Servidor HP + respaldo en S3 + gateway con almacenamiento persistente |

Los pasos, los resultados esperados y la lista de revisión están en la **Guía de
configuración y revisión** que entrega el docente. Diseño del sistema: [docs/arquitecturas.md](docs/arquitecturas.md).

## Estructura

```
servicio/            Servicio de delimitación v1.0.0 (FastAPI): POST /trabajos, /salud, /metrics
ingesta/             Suscriptor MQTT + SQLite (sin duplicados) y sincronizador hacia S3 (Híbrida)
edge/firmware/       ESP32 LoRa 915 MHz: nodo de campo y gateway (MODO_HIBRIDO 0/1)
edge/simulador/      Gateway simulado para pruebas en el laboratorio
deploy/comun.env     Configuración ÚNICA compartida por las tres arquitecturas (no se modifica)
deploy/base.yml      Servicios comunes · deploy/hibrida.yml: sincronizador (solo Híbrida)
deploy/arquitecturas/ Lo único propio de cada arquitectura
deploy/levantar.sh   Despliega cloud | fog | hibrida y registra cada despliegue
deploy/observabilidad/ Prometheus + Grafana
pruebas/carga/       k6: pruebas de estrés (estres, pico, resistencia)
pruebas/sre/         SLO, sonda de disponibilidad, caos controlado
herramientas/        Datos de prueba, verificación de configuración e identidad, ficha del host, DORA
tests/               Pruebas automáticas (pytest)
```

## Prueba local rápida (sin Docker)

```bash
pip install -r servicio/requirements.txt -r ingesta/requirements.txt pytest httpx
INGESTA_SIN_MQTT=1 DB_PATH=/tmp/l.db pytest -q          # todas deben pasar
python herramientas/generar_celdas.py --salida datos    # celdas_300/1000/2500.json
cd servicio && uvicorn app:app --port 8000              # http://localhost:8000/docs
```

## Fase 1 · Infraestructura con simuladores (hasta el 22 de diciembre de 2026)

Sin el sistema AgriSmart y sin sensores: se despliega un servicio de prueba (`infraestructura/banco`),
el broker MQTT con contraseña, iperf3 y el monitoreo (node-exporter, cAdvisor), con la misma
configuración en las tres arquitecturas.

```bash
export MQTT_USUARIO=<usuario> MQTT_CLAVE=<clave>
deploy/levantar_infra.sh <cloud|fog|hibrida> up
python herramientas/verificar_configuracion.py --fase infra --informe evidencias/<arq>/configuracion.md

pruebas/infra/host_bench.sh <arq>                                   # en el servidor: CPU, memoria, disco
pruebas/infra/red.sh <arq> <IP_tailscale>                            # en el laboratorio: ping e iperf3
k6 run -e URL=http://<IP_tailscale>:8000 -e ARQ=<arq> -e TIPO=estres pruebas/infra/estres_infra_k6.js   # estres | pico | resistencia
pruebas/infra/corte_simulador.sh <arq> <IP_broker> carga             # carga | corte60 | corte300 (gateway simulado)
pruebas/infra/prueba_s3.sh                                           # solo Híbrida
python pruebas/sre/sondeo_slo.py --arq <arq> --base http://<IP_tailscale> --puertos 8000 --tcp 1883 \
       --slo pruebas/infra/slo_infra.json --salida resultados/infra/<arq>/sre_24h --duracion-min 1440
pruebas/infra/caos_infra.sh <arq> todos                              # en el servidor
python herramientas/dora.py --despliegues resultados/dora/despliegues_infra.csv --arq <arq>
```

## Despliegue del sistema (Fase 2)

```bash
docker build -t agrismart/servicio-zonas:1.0.0 servicio
docker build -t agrismart/ingesta:1.0.0 ingesta

# Credenciales MQTT (las mismas en las tres arquitecturas y en el config.h del gateway)
export MQTT_USUARIO=<usuario>
export MQTT_CLAVE=<clave>

deploy/levantar.sh cloud up        # Grupo 1, en la instancia EC2
deploy/levantar.sh fog up          # Grupo 2, en el servidor HP
deploy/levantar.sh hibrida up      # Grupo 3, en el servidor HP (exportar antes las credenciales de AWS)
deploy/levantar.sh hibrida up --perfil laboratorio   # Híbrida con MinIO en lugar de S3
deploy/levantar.sh <arq> ps | down | logs
```

Comprobaciones:

```bash
python herramientas/verificar_configuracion.py --informe evidencias/<arq>/configuracion.md
herramientas/registrar_host.sh > evidencias/<arq>/host.txt
python herramientas/verificar_identidad.py datos/celdas_300.json --url cloud=http://... --url fog=http://... --url hibrida=http://...
```

## Pruebas de estrés, DORA y SRE

```bash
mkdir -p resultados/estres
k6 run -e URL=http://100.x.y.z:8000 -e ARQ=<arq> -e TIPO=estres -e TAMANO=1000 pruebas/carga/estres_k6.js   # estres | pico | resistencia
python pruebas/sre/sondeo_slo.py --arq <arq> --base http://100.x.y.z --duracion-min 1440
pruebas/sre/caos.sh <arq> todos                                                                           # en el servidor
python herramientas/comparar_lecturas.py --ingesta http://100.x.y.z:8001 --corrida <corrida> --enviados <enviados.csv>   # pérdida de lecturas
python herramientas/dora.py --arq <arq> --json evidencias/<arq>/dora/dora.json
```

## Firmware ESP32

1. Arduino IDE con el core ESP32 ≥ 2.0 y las bibliotecas indicadas en cada `.ino`.
2. `edge/firmware/nodo_lora`: cambiar `NODO_ID` por placa y calibrar `ADC_SECO`/`ADC_AGUA`.
3. `edge/firmware/gateway_lora/config.h`: WiFi, IP del broker y `MODO_HIBRIDO`
   (0 = Cloud y Fog, 1 = Híbrida).
4. Revisar los pines LoRa según el modelo de placa (TTGO LoRa32 / Heltec).

## Reglas

- No se modifican `deploy/comun.env`, `deploy/base.yml`, `servicio/` ni `ingesta/`.
- Todo cambio entra por *pull request* aprobado por el docente.
- Ninguna credencial se sube al repositorio.
