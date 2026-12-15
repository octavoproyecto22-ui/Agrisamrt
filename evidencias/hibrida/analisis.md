# Análisis de resultados · Fase 1 · Híbrida

Grupo 3 · Híbrida (servidor Lenovo ThinkSystem SR250 V3 + S3) · Pruebas del 15/12/2026, generador en el computador del laboratorio (WSL, k6 v2.4.0)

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
| Red (`red.json`) | *Pendiente: pérdida, latencia y Mbps (se mide el 16/12 por la LAN)* |

## 5. Cortes de red con el gateway simulado

*Pendiente (16/12).* En la Híbrida el gateway simulado es persistente: guarda cada lectura en `cola.db` y la reenvía al volver la red. Se espera **0 % de pérdida** en los cortes de 60 y 300 s, con lecturas que llegan tarde. La diferencia con Fog, que pierde unas 600 y unas 3 000 lecturas, mide el efecto del almacenamiento en el gateway.

| Prueba | Generadas | Recibidas | Pérdida | Retardo p95 | Recuperación |
|---|---|---|---|---|---|
| Carga (200 nodos, 10 min) | | | | | |
| Corte 60 s | | | | | |
| Corte 300 s | | | | | |

## 6. S3 con permisos mínimos

50 de 50 archivos subidos; listar el bucket y descargar un objeto fueron **rechazados** (`"minimo_privilegio_correcto": true`). La velocidad (0,27 MB/s) no refleja la red ni el bucket: `prueba_s3.sh` arranca un contenedor `amazon/aws-cli` por cada archivo, unos 4 s cada uno. El script genera JSON con coma decimal si el servidor está en español, así que se ejecutó con `LC_NUMERIC=C`, sin modificarlo (reportado al docente).
