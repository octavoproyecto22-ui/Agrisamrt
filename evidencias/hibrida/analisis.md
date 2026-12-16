# Análisis de resultados · Fase 1 · Híbrida

Grupo 3 · Híbrida (servidor Lenovo ThinkSystem SR250 V3 + S3) · Pruebas del 15 y 16/12/2026, generador en el computador del laboratorio (WSL, k6 v2.4.0)

## 1. Condiciones de la medición

- **Servicio de prueba (`banco`):** límite de **2 CPU y 3 GB**, igual en las tres arquitecturas (`deploy/comun.env`). El servidor tiene 12 hilos y 15 GB de RAM.
- **Red usada para las pruebas: la LAN de la UTC (172.16.40.249), no Tailscale.** Desde el Wi-Fi de la UTC no se alcanza el servidor de control de Tailscale, así que la laptop no pudo unirse. El computador y el servidor están en la misma red, donde Tailscale también iría directo, por lo que la latencia es comparable.
- **Gráficos de contenedores:** **cAdvisor v0.49.1 no reconoce los contenedores con Docker 29** (error `failed to identify the read-write layer ID … layerdb/mounts/…`). Por eso las consultas `container_*{name=~".*banco.*"}` quedan vacías. La CPU y la memoria del banco se midieron con `docker stats` cada 6 s en el servidor (gráfico `banco_resistencia.png`). Error reportado al docente.

## 2. Estrés HTTP con k6

| Prueba | Usuarios | Peticiones | Peticiones/s | p95 | p99 | Errores |
|---|---|---|---|---|---|---|
| Escalones (`estres-estres.json`) | 1 → 128 | 150 693 | 167,4 | **661 ms** | 895 ms | **0 %** |
| Pico (`estres-pico.json`) | 1 → 64 en 10 s | 28 808 | 110,8 | **317 ms** | 403 ms | **0 %** |
| Resistencia (`estres-resistencia.json`) | 8 durante 31 min | 229 190 | 121,3 | **175 ms** | 414 ms | **0 %** ¹ |

¹ Una sola petición (`/cpu`, a las 14:57) superó el tiempo máximo de 60 s y se cortó: 1 de 229 190 (0,0004 %).

### Punto de quiebre

**No hubo punto de quiebre en el rango de la prueba.** Con 128 usuarios, el máximo de la prueba de escalones, el p95 se mantuvo por debajo de 2 s y no hubo errores. Se informa entonces que el servicio soporta al menos 128 usuarios simultáneos dentro de la referencia (< 1 % de error y p95 < 2 s).

La latencia sí crece con la carga. El p95 medido en el servidor sube de unos 20 ms con 1 usuario a unos 180 ms con 128, mientras que el rendimiento se estabiliza en unas **167 peticiones/s**. Es el comportamiento típico de un recurso saturado: a partir de cierto número de usuarios ya no se atienden más peticiones por segundo, solo aumenta el tiempo en cola.

### Pico

Tras el pico de 64 usuarios el servicio volvió a la latencia previa sin errores. En el panel 4 de `graficos.png` (p95 medido en el servidor), el valor con 1 usuario es de **~18 ms antes del pico (~14:11)** y de **~18 ms después (~14:15)**; durante el pico sube a ~100 ms. La diferencia está dentro de la referencia de **±20 %** (lectura del gráfico de Prometheus).

### Resistencia

En 31 minutos con 8 usuarios, **la memoria del banco no creció**: mediana de 110 MiB, con 110,1 MiB en los primeros 5 min y 110,3 MiB en los últimos 5 min (de 3 GiB disponibles). Los picos aislados de hasta 208 MiB son la ruta `/memoria`, que reserva memoria y la libera enseguida. No hay indicios de fuga de memoria.

## 3. Cuello de botella

**El cuello de botella es la CPU del contenedor del servicio (límite de 2 CPU).** No son la memoria, la red ni el servidor:

| Recurso | Evidencia | ¿Limita? |
|---|---|---|
| **CPU del contenedor** | En la resistencia, con solo 8 usuarios, la CPU del banco tuvo una mediana de 0,97 núcleos, un p95 de 1,79 y llegó a **1,99 núcleos**, es decir, al límite (`banco_resistencia.png`). La petición cortada de las 14:57 coincide con un tramo de 1,8–1,9 núcleos. | **Sí** |
| CPU del servidor | Durante el estrés no pasó de ~15–17 %, que corresponde a 2 de 12 núcleos. El resto del servidor quedó libre. | No |
| Memoria | ~110 MiB de 3 GiB; plana en la resistencia. | No |
| Red | El tráfico durante el estrés fue de unos pocos Mbps en una LAN gigabit (`graficos.png`). | No |
| Disco | No interviene en estas pruebas. El servidor usa discos mecánicos: 268 IOPS aleatorios y 192 MB/s secuenciales (`host_bench.json`). Será relevante en la Fase 2 para la base de lecturas. | No (Fase 1) |

Como el límite es una decisión de configuración igual para los tres grupos (2 CPU), el resultado es esperado. Con el mismo límite, el punto de saturación debería ser parecido en Cloud, Fog e Híbrida, y las diferencias deberían venir de la red (latencia hasta AWS en Cloud).

## 4. Rendimiento del servidor y de la red

| Medida | Resultado |
|---|---|
| CPU (sysbench, 2 hilos, 60 s) | 9 088 eventos/s |
| Memoria (sysbench) | 9 777 MiB/s |
| Disco aleatorio 4K (fio) | 268 IOPS de lectura y 268 de escritura, p95 de 107 ms (HDD) |
| Disco secuencial 1M | 192 MB/s |
| Red (`red.json`, LAN de la UTC por Wi-Fi) | **0 % de pérdida** en 200 pings; latencia mín. 2,4 / prom. 10,1 / máx. 137 ms, variación 18,3 ms; iperf3 92,6 Mbps de subida y 90,1 de bajada |

## 5. Carga MQTT y cortes de red con el gateway simulado

En la Híbrida el gateway simulado es **persistente**: guarda cada lectura en `cola.db` y la envía con QoS 1 (máximo 20 sin confirmar). Durante un corte acumula; al volver la red reenvía en orden.

| Prueba | Generadas | Recibidas | Pérdida | Retardo p50 | Retardo p95 | Duración del corte | Recuperación |
|---|---|---|---|---|---|---|---|
| Carga (200 nodos, 10 min) | 85 400 | 85 400 | **0 %** | 5,9 s | 49,1 s | — | — |
| Corte 60 s (10 nodos) | 3 000 | 3 000 | **0 %** | 0,12 s | 52,3 s | 61,1 s | 13,0 s |
| Corte 300 s (10 nodos) | 5 400 | 5 400 | **0 %** | 46,0 s | 279,7 s | 301,1 s | 16,1 s |

- **Cortes: cumple la referencia de la Híbrida** (0 % de pérdida; las lecturas llegan tarde). Las ~600 y ~3 000 lecturas generadas durante los cortes, que Cloud y Fog pierden con el gateway volátil, aquí se guardaron y llegaron al volver la red. El retardo p95 ≈ duración del corte es justamente ese grupo de lecturas que esperó en la cola. Tras volver la red, la cola se vació en 13 y 16 s.
- **Carga: 0 % de pérdida** (referencia ≤ 0,1 %).
- **La carga generó 85 400 lecturas y no las 120 000 nominales** (200 × 600 s). El gateway persistente escribe cada lectura en SQLite antes de enviarla, en el computador del laboratorio. Con 200 nodos, cada ciclo tardó ~1,4 s en lugar de 1 s (427 ciclos en 10 min). Es un límite del generador, no del servidor. Al comparar con Fog se usa el **porcentaje de pérdida**, no el número absoluto.
- **Retardo de la carga (p95 de 49 s):** con 200 nodos el envío queda limitado por la ventana de 20 mensajes sin confirmar de QoS 1, y las lecturas esperan en la cola del gateway. El servidor no es el que retrasa: no hubo pérdidas, y el broker tiene su propio límite de 0,5 CPU, igual en los tres grupos.

## 6. S3 con permisos mínimos

50 de 50 archivos subidos; listar el bucket y descargar un objeto fueron **rechazados** (`"minimo_privilegio_correcto": true`). La velocidad (0,27 MB/s) no refleja la red ni el bucket: `prueba_s3.sh` arranca un contenedor `amazon/aws-cli` por cada archivo, unos 4 s cada uno. El script genera JSON con coma decimal si el servidor está en español, así que se ejecutó con `LC_NUMERIC=C`, sin modificarlo (reportado al docente).

## 7. Caos y reinicio

Las tres fallas de `caos.csv` se recuperaron solas: caída del servicio en 2 s, del broker en 2 s y reinicio de contenedores en 1 s, todas por debajo del objetivo de 60 s. La sonda de 30 min (`sre_caos/`) dio p95 de 109 ms y disponibilidad de 84 %. Esa disponibilidad la explica el reinicio del servidor, que tardó 5 min 05 s por un ajuste sobrante del Módulo 6. Una vez corregido, el reinicio tarda 2 min 13 s (`reinicio.txt`, `reinicio2.txt`). Ver `postmortem.md`.
