# Runbook · Infraestructura Híbrida (Fase 1)

Servidor `agrismart-hibrida` · LAN `172.16.40.249` · Tailscale `agrismart-hibrida` · repo en `/opt/agrismart`.
Todos los comandos se ejecutan en el servidor como `agrismart`, desde `/opt/agrismart`, salvo que se indique otra cosa.

> Ninguna contraseña va en este archivo. `MQTT_USUARIO` y `MQTT_CLAVE` se exportan en la terminal desde el gestor de contraseñas del grupo, solo cuando hacen falta.

## Comprobación rápida (sirve para todas las fallas)

```bash
deploy/levantar_infra.sh hibrida ps                       # 5 contenedores "Up"; banco y cadvisor "(healthy)"
curl -s localhost:8000/salud; echo                       # {"estado":"ok",...,"arquitectura":"hibrida"}
(exec 3<>/dev/tcp/127.0.0.1/1883) && echo "broker ok"    # el puerto MQTT acepta conexiones
```

Desde la laptop del laboratorio: en Prometheus (`prom-hibrida`), los 3 objetivos `up{arquitectura="hibrida"}` deben estar en 1.

## Contactos

| Rol | Cuándo se le avisa |
|---|---|
| Responsable del servidor (de turno) | Siempre, en cuanto se detecta la falla |
| Coordinador del grupo Híbrida | Si la falla dura más de 5 min o se repite el mismo día |
| Grupo Fog | Si la causa es de configuración, porque el servidor Fog debe ser espejo y puede tener lo mismo |
| Docente (Ing. Manuel Villa) | Si la causa está en archivos comunes (`deploy/`, `infraestructura/`, `servicio/`, `ingesta/`, scripts de `pruebas/`) — esos archivos no se modifican, se reportan |

Toda falla se anota en `bitacora.md`: qué pasó, quién la atendió, problema y solución.

## Falla 1 · Caída del servicio (`banco`, puerto 8000)

- **Cómo se detecta:**
  - La sonda abre un incidente en `http:8000` (`incidentes.csv`).
  - `curl localhost:8000/salud` no responde.
  - En Prometheus, el objetivo `:8000` pasa a 0.
- **Recuperación automática:** Docker reinicia el contenedor por la política `unless-stopped`. Medido en `caos.csv`: **2 s**.
- **Si no vuelve en 60 s:**
  ```bash
  deploy/levantar_infra.sh hibrida ps
  deploy/levantar_infra.sh hibrida logs --tail 50 banco
  deploy/levantar_infra.sh hibrida restart banco
  ```
  Si el contenedor queda en `Exited` o reiniciándose en bucle, revisar memoria y disco (`free -h`, `df -h /`) antes de redesplegar.
- **Reproducir la falla a mano:** la imagen del banco no trae el comando `kill`, así que se usa:
  ```bash
  docker exec "$(deploy/levantar_infra.sh hibrida ps -q banco)" sh -c 'kill -TERM 1'
  ```
  La falta de `kill` ya está reportada al docente, porque afecta a `caos_infra.sh`.
- **A quién se avisa:** responsable del servidor.

## Falla 2 · Caída del broker MQTT (`mosquitto`, puerto 1883)

- **Cómo se detecta:**
  - La sonda abre un incidente en `tcp:1883`.
  - La comprobación de puerto falla.
  - El gateway registra reconexiones.
- **Recuperación automática:** `unless-stopped`. Medido: **2 s**.
- **Impacto en los datos:** ninguno. En la Híbrida el gateway persistente guarda las lecturas en su cola (`cola.db`) y las reenvía al volver el broker. En `corte300` llegaron 5400 de 5400 lecturas.
- **Si no vuelve en 60 s:**
  ```bash
  deploy/levantar_infra.sh hibrida logs --tail 50 mosquitto
  deploy/levantar_infra.sh hibrida restart mosquitto
  ```
  Si los clientes reciben "not authorised", la clave con la que se desplegó no coincide con la del grupo. Hay que exportar `MQTT_USUARIO` y `MQTT_CLAVE` de nuevo, verificando que la clave tenga la longitud correcta, y redesplegar con `deploy/levantar_infra.sh hibrida up`. Solo se recrea mosquitto.
- **Comprobar autenticación:** debe rechazar la conexión sin usuario y aceptar la publicación con usuario (como en `mqtt_auth.txt`).
- **A quién se avisa:** responsable del servidor; también a Fog y Cloud si se cambió la clave, porque es la misma para los tres grupos.

## Falla 3 · Reinicio de todos los contenedores

- **Cómo se detecta:** la sonda ve una caída de 1–2 s en los dos puertos a la vez, y en `ps` todos los contenedores muestran "Up" con pocos segundos.
- **Recuperación automática:** `deploy/levantar_infra.sh hibrida restart` vuelve a levantar los cinco. Medido: **1 s**.
- **Si alguno no vuelve:**
  ```bash
  deploy/levantar_infra.sh hibrida ps
  ```
  Reiniciar solo el que falte. **Nunca** usar `down -v`, porque borra el volumen de datos de mosquitto.
- **A quién se avisa:** responsable del servidor.

## Falla 4 · Reinicio o apagón del servidor

- **Cómo se detecta:**
  - La sonda abre incidentes en los dos puertos a la vez.
  - El servidor no responde a `ping 172.16.40.249`.
  - En Prometheus, los tres objetivos caen juntos.
  - Al volver, `node_boot_time_seconds` cambia.
- **Recuperación automática:**
  1. La BIOS enciende el servidor al volver la energía (`bios.png`).
  2. Ubuntu arranca.
  3. Docker arranca solo (servicio `enabled`).
  4. Los contenedores vuelven por `unless-stopped`.
  
  Tiempo medido: **2 min 13 s** desde la orden de reinicio hasta `/salud` ok (`reinicio2.txt`).
- **Si no vuelve en 5 min:**
  1. Ir al servidor y comprobar energía y pantalla. Si está en la BIOS o en GRUB, continuar el arranque.
  2. Entrar por consola y revisar:
     ```bash
     ip -4 addr show eno2                        # debe tener 172.16.40.249/22
     systemctl status docker --no-pager
     systemd-analyze blame | head -8             # qué servicio retrasa el arranque
     systemctl cat docker.service | grep '^# /etc'   # ajustes agregados a Docker: debe salir vacío
     deploy/levantar_infra.sh hibrida ps
     ```
  3. Si `systemctl cat` muestra algún archivo, es un ajuste agregado a mano, como el del Módulo 6 (ver `postmortem.md`). Moverlo a un respaldo, ejecutar `sudo systemctl daemon-reload` y reiniciar Docker.
  4. Si los contenedores no están, porque se detuvieron a mano antes del reinicio y `unless-stopped` no los levanta: exportar `MQTT_USUARIO` y `MQTT_CLAVE` y ejecutar `deploy/levantar_infra.sh hibrida up`.
- **Impacto en los datos:** el gateway persistente encola mientras el servidor está caído; no se pierden lecturas.
- **A quién se avisa:**
  - Responsable del servidor.
  - Si pasaron más de 5 min: coordinador del grupo.
  - Si la causa es de configuración: grupo Fog.

## Volver al Módulo 6 (solo si el docente lo pide)

Para restaurar el estado anterior a la Fase 1, ejecutar en el servidor:

```bash
sudo rm -rf /opt/agrismart && sudo mv /opt/agrismart-m6 /opt/agrismart
cd ~octavo-hibrido/respaldo_m6 && while read c p; do docker update --restart=$p $c; docker start $c; done < politicas.txt
sudo cp user.rules user6.rules /etc/ufw/ && sudo ufw reload
sudo mv /opt/agrismart/espera-ip.conf.respaldo /etc/systemd/system/docker.service.d/espera-ip.conf && sudo systemctl daemon-reload
```

Antes, respaldar `evidencias/hibrida/` de la Fase 1.

Ojo con el orden: el respaldo del ajuste se guardó en `/opt/agrismart-m6/`, que con la primera línea pasa a ser `/opt/agrismart/`. Por eso la última línea lo busca ahí.
