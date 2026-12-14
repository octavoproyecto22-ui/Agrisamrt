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
