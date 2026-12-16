# Postmortem · Reinicio del servidor Híbrida tardó 5 min en recuperar el servicio

| | |
|---|---|
| Arquitectura | Híbrida · Lenovo ThinkSystem SR250 V3 (`agrismart-hibrida`) |
| Fecha del incidente | 16/12/2026, 11:31 – 11:36 |
| Tipo | Prueba de caos planificada (reinicio ordenado del servidor, guía 6.6) |
| Duración sin servicio | **293 s** según el vigilante (11:31:22 → 11:36:15); 289,8 s en `/salud` y 281,7 s en MQTT según la sonda |
| Estado | Resuelto y verificado el mismo día (segundo reinicio: 118 s sin servicio) |
| Formato | Sin culpables: se describen sistemas y decisiones, no personas |

## 1. Resumen

En la prueba de caos se reinició el servidor con `sudo reboot`. Los cinco contenedores volvieron solos (política `unless-stopped`), pero el servicio tardó **5 min 05 s** desde la orden de reinicio hasta que `/salud` respondió `ok`. Es la falla que más tardó de toda la prueba: las tres fallas del script de caos se recuperaron en 1–2 s.

La causa fue un ajuste de systemd que quedó del Módulo 6 en el mismo servidor. Hacía que Docker esperara **180 s** a una IP que ya no estaba configurada en ningún archivo. Se desactivó (con respaldo) y un segundo reinicio bajó el tiempo total a **2 min 13 s**.

## 2. Cronología (16/12/2026, hora de Ecuador)

| Hora | Evento | Fuente |
|---|---|---|
| 11:22 | Arranca la sonda de caos de 30 min en la laptop del laboratorio | `sre_caos/` |
| 11:22 – 11:30 | Script de caos: caída del servicio (2 s), del broker (2 s) y reinicio de contenedores (1 s); todo vuelve solo | `caos.csv` |
| 11:31:10 | Se ordena el reinicio del servidor | `reinicio.txt` |
| 11:31:22 | El vigilante de la laptop detecta `/salud` caído | `reinicio.txt` |
| 11:31:25 / 11:31:28 | La sonda abre incidente en `http:8000` y en `tcp:1883` | `sre_caos/incidentes.csv` |
| 11:32:02 | Arranca el kernel (fin de apagado, firmware y cargador) | `reinicio.txt` (`uptime -s`) |
| 11:32 – 11:35 | `docker.service` no arranca: su `ExecStartPre` (`espera-ip.sh`) espera 90 × 2 s | `journalctl -u docker` |
| 11:36:09 | Vuelve el broker MQTT | `sre_caos/incidentes.csv` |
| 11:36:14 – 11:36:15 | Vuelve `/salud` (sonda y vigilante) | `incidentes.csv`, `reinicio.txt` |
| Después del reinicio | Diagnóstico: `systemd-analyze blame` muestra `docker.service` en **3 min 7 s**; el journal muestra la espera de `espera-ip.sh` | terminal del servidor |
| 11:53 | Termina la sonda: disponibilidad 84,03 %, 2 incidentes, p95 109 ms | `sre_caos/slo.json` |
| 11:56 | Se mueve el ajuste a `/opt/agrismart-m6/espera-ip.conf.respaldo` y se recarga systemd | terminal del servidor |
| 11:57:23 | Segundo reinicio para verificar | `reinicio2.txt` |
| 11:57:38 | Vigilante: servicio caído | `reinicio2.txt` |
| 11:58:16 | Arranca el kernel | `reinicio2.txt` |
| 11:59:36 | `/salud` = `ok`. `docker.service` ahora tarda 15,3 s | `reinicio2.txt`, `arranque2.txt` |

## 3. Causa

El servidor se usó antes para el **Módulo 6** (sincronización fog–cloud). En ese módulo se agregó el ajuste `/etc/systemd/system/docker.service.d/espera-ip.conf`, que ejecuta `/usr/local/sbin/espera-ip.sh` antes de arrancar Docker. El script lee `EDGE_IP` de `/opt/agrismart/edge/.env` y espera hasta 3 minutos a que esa IP aparezca en la red. En el Módulo 6 eso era correcto: evitaba que los contenedores arrancaran sin red.

Para la Fase 1 se respaldó el Módulo 6: contenedores detenidos, carpeta movida a `/opt/agrismart-m6` y reglas de ufw respaldadas. Pero el inventario no incluyó los **ajustes de systemd**. En la ruta del nuevo repositorio ya no existe `edge/.env`, así que la IP leída queda vacía y la condición nunca se cumple. El script agota los 180 s y recién ahí deja arrancar Docker.

| | 1.er reinicio | 2.º reinicio (sin el ajuste) |
|---|---|---|
| `docker.service` en `systemd-analyze blame` | 3 min 7 s | 15,3 s |
| Kernel → `/salud` ok | 253 s | 80 s |
| Orden de reinicio → `/salud` ok | **305 s** | **133 s** |
| Servicio caído (vigilante) | 293 s | 118 s |

La diferencia entre los dos reinicios (~173 s) coincide con la espera de 180 s del script.

**Factor contribuyente:** el servidor es una máquina compartida entre módulos, y no había una lista de lo que cada módulo cambia fuera del repositorio (systemd, ufw, netplan, sshd).

## 4. Impacto en el SLO

- **Ventana de caos (30 min):** disponibilidad 84,03 % frente al SLO de 99,5 %. En `slo.json`, "presupuesto consumido" = 3194 %: el presupuesto de una ventana de 30 min es solo 9 s (0,5 % de 1800 s), y el reinicio lo excede. Es esperado en una prueba de caos; el SLO de 99,5 % se evalúa con la sonda de 24 h.
- **Expresado en un día:** el presupuesto de error diario es 0,5 % × 86 400 s = **432 s**. Un reinicio con la falla consume **68 %** del presupuesto (293 s). Sin la falla consume **27 %** (118 s).
- **Latencia:** p95 de `/salud` 109,3 ms, dentro del SLO de 300 ms.
- **Objetivo de restauración de 60 s:** aplica a las tres fallas del script, y las tres lo cumplen (1–2 s). Para el reinicio del servidor, la guía acepta "lo que tarde el arranque".
- **Datos:** durante esta prueba no había gateway enviando. Por diseño, en la Híbrida el gateway persistente guarda las lecturas en su cola y las reenvía: en `corte300` (5 min sin red) llegaron 5400 de 5400. Un reinicio de este tamaño **no pierde lecturas**, solo las retrasa.

## 5. Acciones

| # | Acción | Responsable (rol) | Estado |
|---|---|---|---|
| 1 | Desactivar `espera-ip.conf`, con respaldo en `/opt/agrismart-m6/espera-ip.conf.respaldo` | Responsable del servidor | Hecho, 16/12 11:56 |
| 2 | Verificar con un segundo reinicio medido | Responsable del servidor | Hecho: 133 s (`reinicio2.txt`, `arranque2.txt`) |
| 3 | Agregar la restauración del ajuste a las instrucciones de vuelta al Módulo 6 | Responsable del servidor | Hecho (ver `runbook.md`) |
| 4 | Agregar al runbook la revisión de ajustes de systemd tras cada reinicio o cambio de módulo | Grupo Híbrida | Hecho (`runbook.md`, falla 4) |
| 5 | Agregar la revisión de ajustes de systemd y de la edición de Ubuntu a `huella_espejo.sh`, y compararla con el servidor Fog | Grupo Híbrida y grupo Fog | Script actualizado; comparación pendiente |
| 6 | Configurar en la BIOS el encendido automático al volver la energía (`bios.png`) | Responsable del servidor | Pendiente |

**Fuera de alcance:** el arranque restante (firmware 31,6 s y servicios propios de la edición Desktop, como `plymouth-quit-wait`) no se modifica. La configuración debe mantenerse igual a la del espejo Fog, y el docente aceptó la diferencia de edición de Ubuntu.

## 6. Lecciones

- **Qué salió bien:** los contenedores volvieron solos sin intervención; la sonda y el vigilante, dos fuentes independientes, coinciden en ±3 s; el Módulo 6 se había respaldado, así que el arreglo fue mover un archivo y no borrarlo.
- **Qué salió mal:** al reusar el servidor se revisó lo visible (contenedores, puertos, carpeta) pero no los ajustes del sistema que Docker hereda.
- **Dónde tuvimos suerte:** se descubrió en un reinicio planificado, de día y con el equipo presente, y no en un corte de luz de noche durante la sonda de 24 h.

Evidencias: `reinicio.txt`, `reinicio2.txt`, `arranque2.txt`, `caos.csv`, `sre_caos/`.
