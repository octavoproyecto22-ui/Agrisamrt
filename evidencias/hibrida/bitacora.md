# Bitácora · Fase 1 · Arquitectura Híbrida

Grupo 3 · Híbrida (servidor HP/Lenovo + S3) · Proyecto AgriSmart Latacunga

Integrantes: Adrian Medina, _(completar)_

> Sin contraseñas, claves ni credenciales. Las horas son de America/Guayaquil.

---

## Lunes 14 de diciembre de 2026

### Qué se hizo

| Hora | Actividad | Quién |
|---|---|---|
| 12:40 | Diagnóstico del servidor (Lenovo ThinkSystem SR250 V3): Ubuntu 24.04.5 LTS, 12 hilos, 15 GB de RAM, reloj sincronizado con chrony (America/Guayaquil), Docker y Tailscale activos. | Adrian Medina |
| 12:45 | Respaldo del sistema del Módulo 6 (lista de contenedores, políticas de reinicio, montajes, reglas de ufw y Netplan) en `~/respaldo_m6`. | Adrian Medina |
| 12:45 | IP fija con Netplan en `eno2`: 172.16.40.249/22, gateway 172.16.40.1, DNS 8.8.8.8 y 8.8.4.4 (perfil de NetworkManager). | Adrian Medina |
| 12:53 | Se detuvieron los 16 contenedores del Módulo 6, sin borrarlos y sin reinicio automático. `/opt/agrismart` se movió a `/opt/agrismart-m6`. | Adrian Medina |
| 12:53 | Actualización del sistema e instalación de los paquetes de la guía (git, curl, chrony, ufw, jq, sysbench, fio, iperf3, mosquitto-clients, python3-pip). | Adrian Medina |
| 12:53 | ufw según la guía: entrada denegada por defecto, todo permitido en `tailscale0` y 22 y 1883/tcp desde la red del laboratorio (172.16.0.0/16). | Adrian Medina |
| 12:59 | Usuario `agrismart` creado (grupos sudo y docker). | Adrian Medina |
| 13:32 | Repositorio: el código del docente (`agrismart-estudiantes.zip`) se subió sin cambios a la rama `fase1` del repositorio del curso (commit `e371b51`). Se creó la rama `fase1-hibrida` y se clonó en `/opt/agrismart`. | Adrian Medina |
| 13:36 | `pruebas/infra/host_bench.sh hibrida` → `host_bench.json`. | Adrian Medina |
| 17:55 | `deploy/levantar_infra.sh hibrida up` → **Despliegue exito**. Los 5 contenedores quedaron en Up y banco en healthy. | Adrian Medina |
| 17:56 | Evidencias: `configuracion.md` (las tres arquitecturas tienen la misma configuración), `host.txt`, `contenedores.txt`, `salud.json`, `mqtt_auth.txt` y `ufw.txt`. | Adrian Medina |
| 18:10 | Bucket `agrismart-lecturas-utc` (us-east-2) con acceso público bloqueado y cifrado SSE-S3 → `s3.png`. | Adrian Medina |
| 18:20 | Usuario IAM `agrismart-sincronizador` sin consola, con política insertada de solo `s3:PutObject` sobre `hibrida/*` → `iam_politica.json`. | Adrian Medina |
| 18:48 | `pruebas/infra/prueba_s3.sh` → `s3.json`: 50 de 50 archivos subidos; listar y descargar rechazados. | Adrian Medina |

### Problemas y solución

| Problema | Causa | Solución |
|---|---|---|
| Los puertos 8000 y 9100 estaban ocupados y `/opt/agrismart` no estaba vacía. | Seguía corriendo el sistema del Módulo 6. | Se detuvo y se respaldó sin borrar nada; es reversible. |
| SSH con `agrismart` rechazado y luego la IP del laboratorio bloqueada (timeout). | `agrismart` no estaba en `AllowUsers` (`/etc/ssh/sshd_config.d/99-agrismart.conf`); los intentos fallidos activaron fail2ban. | Se agregó `agrismart` a `AllowUsers`, se recargó ssh y se desbloqueó la IP en fail2ban. |
| `scp` devolvía "Too many authentication failures". | El cliente de Windows probaba primero sus llaves SSH. | Usar `-o PubkeyAuthentication=no`. |
| El docente entregó el código como zip, sin git. | La guía pide clonar desde GitHub. | El zip se subió sin cambios a la rama `fase1`, que es la base común de los tres grupos. |
| La cuenta de AWS no permite us-east-1 (la región de `hibrida.env`). | El plan de la cuenta solo habilita us-east-2 (Ohio). | El bucket se creó en us-east-2 y la prueba se corrió con `AWS_DEFAULT_REGION=us-east-2`, sin modificar `deploy/`. Hay que avisar al docente para la Fase 2. |
| `s3.json` salió con coma decimal (JSON inválido). | El servidor está en español y `awk` usa coma decimal. | Se repitió la prueba con `LC_NUMERIC=C`, sin modificar el script. Error reportado al docente. |
| S3 a 0,27 MB/s. | `prueba_s3.sh` abre un contenedor `aws-cli` por cada archivo (unos 4 s de arranque cada uno). | No es un problema de red ni del bucket; se explica en `analisis.md`. |

### Pendiente
- Tailscale: consultar al docente si la cuenta la da él o la crea el grupo. Después: `tailscale.txt` y hostname `agrismart-hibrida`.
- BIOS: encendido automático al volver la energía → `bios.png`.
- Desde el laboratorio: `red.sh`; estrés, pico y resistencia con k6 y `graficos.png`; carga MQTT y cortes de 60 y 300 s.
- Caos (sonda de 30 min) y reinicio del servidor.
- Sonda de 24 h: viernes 18, 16:00 → sábado 19, 16:00.
- Pedir a TI la reserva de la IP 172.16.40.249 en el DHCP.

---

## Martes 15 de diciembre de 2026

### Qué se hizo

| Hora | Actividad | Quién |
|---|---|---|
| 10:20 | Comprobación del servidor: los 5 contenedores en Up desde el día anterior, banco en healthy, `/salud` responde ok. | Adrian Medina |
| 10:30 | Prometheus propio en el computador del laboratorio (fuera del repositorio, sin tocar `deploy/`): destinos `servicio`, `cadvisor` y `node` en UP. | Adrian Medina |
| 13:49 | k6 de escalones, 1 → 128 usuarios, 15 min → `estres-estres.json`: p95 de 661 ms, 0 % de errores. | Adrian Medina |
| 14:11 | k6 de pico, 1 → 64 usuarios → `estres-pico.json`: p95 de 317 ms, 0 % de errores. | Adrian Medina |
| 14:31 | k6 de resistencia, 8 usuarios, 31 min → `estres-resistencia.json`: p95 de 175 ms, 0 % de errores (1 petición cortada por tiempo de 229 190). Registro de `docker stats` del banco cada 6 s → `banco_resistencia.csv`. | Adrian Medina |
| 14:35 | Revisión del repositorio del docente en GitLab (`agrismart-arquitecturas`): solo la rama `main`. `deploy/` e `infraestructura/` son idénticos a lo desplegado. Regla: no se modifica `main`; todo entra por merge request. | Adrian Medina |
| 14:52 | Lectura de las guías actualizadas del 15/12: S3 en la cuenta del docente (us-east-1, usuario `grupo-hibrida`), claves en `~/.agrismart/aws.env`, hostname `agrismart-hibrida`, repositorio en GitLab. | Adrian Medina |
| 17:40 | `graficos.png` (CPU y memoria del banco, CPU del servidor, red y p95 del servicio) y `analisis.md` (punto de quiebre y cuello de botella). | Adrian Medina |
| 17:46 | Hostname del servidor cambiado a `agrismart-hibrida`; `host.txt` regenerado. | Adrian Medina |

### Problemas y solución

| Problema | Causa | Solución |
|---|---|---|
| El computador del laboratorio no llega al servidor por Tailscale. | Desde el Wi-Fi de la UTC no se alcanza el servidor de control de Tailscale (*context deadline exceeded*). | Las pruebas se hicieron por la LAN (172.16.40.249), en la misma red donde Tailscale iría directo. Reportado al docente. |
| Las consultas de cAdvisor (`container_*{name=~".*banco.*"}`) quedan vacías. | cAdvisor v0.49.1 (fijado en `comun.env`) no reconoce los contenedores con Docker 29 (`failed to identify the read-write layer ID`). | Se midió la CPU y la memoria del banco con `docker stats` durante la resistencia. Reportado al docente, sin modificar `comun.env`. |
| No hubo punto de quiebre en el estrés. | El servicio se mantuvo dentro de la referencia hasta 128 usuarios. | Se informa en `analisis.md` junto con el cuello de botella: la CPU del contenedor llega a su límite de 2 núcleos. |
| El servidor muestra "Es necesario reiniciar el sistema". | Actualización de systemd del 14/12. | Se reinicia en la prueba de reinicio (criterio 17). |

### Pendiente
- Desde el laboratorio, por la LAN: `red.sh`, carga MQTT y cortes de 60 y 300 s, caos con la sonda de 30 min, reinicio del servidor y BIOS (`bios.png`).
- Del docente: clave de Tailscale de servidores, usuario `grupo-hibrida` y alta como Developer en GitLab. Después: rehacer S3 en us-east-1 y pasar `/opt/agrismart` a GitLab.
- Sonda de 24 h: viernes 18, 16:00 → sábado 19, 16:00.

---

## Miércoles 16 de diciembre de 2026

### Qué se hizo

| Hora | Actividad | Quién |
|---|---|---|
| 10:29 | `pruebas/infra/red.sh` por la LAN → `red.json`: 0 % de pérdida, latencia promedio de 10 ms, ~91 Mbps de subida y bajada. | Adrian Medina |
| 10:35 | Redespliegue de mosquitto con la clave MQTT común de los tres grupos; `mqtt_auth.txt` regenerado (sin usuario: rechazado; con usuario: publicado). | Adrian Medina |
| 10:38 | `corte_simulador.sh hibrida … carga` (200 nodos, 10 min) → 85 400 generadas y 85 400 recibidas, 0 % de pérdida. | Adrian Medina |
| 11:07 | `corte_simulador.sh hibrida … corte60` → 3 000 de 3 000, 0 % de pérdida, recuperación en 13 s. | Adrian Medina |
| 11:12 | `corte_simulador.sh hibrida … corte300` → 5 400 de 5 400, 0 % de pérdida, recuperación en 16 s. | Adrian Medina |
| 11:20 | Suspensión e hibernación deshabilitadas en el servidor (`systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target`). | Adrian Medina |
| 11:22 | Sonda de caos de 30 min en el laboratorio y, en paralelo, `caos_infra.sh hibrida todos` en el servidor → `caos.csv`: servicio en 2 s, broker en 2 s y reinicio de contenedores en 1 s. | Adrian Medina |
| 11:31 | Primer reinicio del servidor → `reinicio.txt`: 5 min 05 s hasta `/salud` ok. | Adrian Medina |
| 11:53 | Fin de la sonda de caos → `sre_caos/`: 84 % de disponibilidad (por el reinicio), p95 de 109 ms, 2 incidentes. | Adrian Medina |
| 11:56 | Se desactivó el ajuste `espera-ip.conf` que quedó del Módulo 6, con respaldo en `/opt/agrismart-m6/`. | Adrian Medina |
| 11:57 | Segundo reinicio → `reinicio2.txt` y `arranque2.txt`: 2 min 13 s hasta `/salud` ok; `docker.service` pasó de 3 min 7 s a 15 s. | Adrian Medina |
| 12:06 | `runbook.md` y `postmortem.md`. | Adrian Medina |
| 12:10 | Resultados del laboratorio copiados a `evidencias/hibrida/` (`red.json`, `carga/`, `corte60/`, `corte300/`, `sre_caos/`), solo los archivos que pide la guía. | Adrian Medina |

### Problemas y solución

| Problema | Causa | Solución |
|---|---|---|
| La carga MQTT fallaba con "not authorised". | La clave se pegó repetida al exportarla y mosquitto quedó desplegado con una clave distinta a la del grupo. | Se abortó la carga, se exportó la clave limpia y se redesplegó; solo se recreó mosquitto. Se repitió la carga desde cero. |
| `corte_simulador.sh` daba duraciones de corte un millón de veces mayores y la recuperación vacía. | En Ubuntu 26.04 (WSL), `date +%s%3N` de uutils devuelve nanosegundos en lugar de milisegundos. | Envoltorio de `date` en `~/bin` del computador del laboratorio (fuera del repositorio) que devuelve milisegundos. Los cortes se repitieron. Reportado al docente. |
| `caos_infra.sh` fallaba en la caída del servicio. | La imagen del banco no trae el comando `kill`. | Se usó una copia temporal del script que solo cambia `kill -TERM 1` por `sh -c 'kill -TERM 1'` (diferencia de 2 líneas); la copia se borró. El script original no se modificó. Reportado al docente. |
| El reinicio del servidor tardó 5 min. | Ajuste de systemd del Módulo 6 que hacía esperar 180 s a Docker por una IP que ya no está configurada. | Se desactivó con respaldo y se verificó con un segundo reinicio (2 min 13 s). Detalle en `postmortem.md`. |
| La edición de Ubuntu es distinta a la del grupo Fog (Desktop frente a Server). | Así se instalaron los servidores. | El docente indicó que no hay problema mientras la configuración sea igual. Se revisa con `huella_espejo.sh`. |

### Pendiente
- BIOS: encendido automático al volver la energía → `bios.png`.
- Comparar `huella_espejo.sh` con el servidor del grupo Fog.
- Del docente: clave de Tailscale de servidores, usuario `grupo-hibrida` (rehacer S3 en us-east-1) y alta como Developer en GitLab; después pasar `/opt/agrismart` a GitLab.
- Sonda de 24 h: viernes 18, 16:00 → sábado 19, 16:00.
- 22/12: DORA (`dora.json`, `dora.md`) y merge request "Fase 1 · Híbrida".
