#!/usr/bin/env bash
# Pruebas de caos (SRE) — mismas fallas, mismo orden y mismas esperas en las tres arquitecturas.
# Se ejecuta EN el servidor (por SSH sobre Tailscale) mientras, en el computador del docente,
# corre pruebas/sre/sondeo_slo.py contra ese servidor.
#
#   pruebas/sre/caos.sh <cloud|fog|hibrida> <escenario|todos>
#
# Escenarios:
#   caida-servicio   el proceso del servicio termina; Docker debe reiniciarlo solo
#   caida-broker     el broker MQTT termina; gateway e ingesta deben reconectarse
#   ingesta-parada   la ingesta se detiene 60 s; las lecturas QoS 1 deben esperar en el broker
#   reinicio-total   se reinician todos los contenedores a la vez
# (El reinicio del servidor completo se hace a mano: `sudo reboot`, y se anota en la bitácora.)
#
# Registra en resultados/sre/<arq>/caos.csv la hora de cada falla y la hora en que /salud
# vuelve a responder (tiempo de restauración).
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
ARQ="${1:?arquitectura}"; ESC="${2:?escenario}"
L="$RAIZ/deploy/levantar.sh"
OUT="$RAIZ/resultados/sre/$ARQ"; mkdir -p "$OUT"
CSV="$OUT/caos.csv"; [ -f "$CSV" ] || echo "escenario,ts_falla_ms,ts_recuperado_ms,restauracion_s,resultado" > "$CSV"
ms() { date +%s%3N; }
cid() { "$L" "$ARQ" ps -q "$1"; }

responde() {  # $1 = puerto: 1883 = broker MQTT acepta conexiones; otro = /salud responde "ok"
  if [ "$1" = "1883" ]; then (exec 3<>/dev/tcp/127.0.0.1/1883) 2>/dev/null
  else curl -fsS --max-time 2 "http://localhost:$1/salud" 2>/dev/null | grep -q '"ok"'; fi
}

esperar() {  # $1 = puerto; espera hasta 300 s
  local fin=$(( $(date +%s) + 300 ))
  while [ "$(date +%s)" -lt "$fin" ]; do
    responde "$1" && return 0
    sleep 1
  done
  return 1
}

registrar() {  # escenario, ts_falla, puerto a esperar
  if esperar "$3"; then
    local t=$(ms); echo "$1,$2,$t,$(( (t - $2) / 1000 )),ok" | tee -a "$CSV"
  else
    echo "$1,$2,,,no_recupero" | tee -a "$CSV"
  fi
}

caida_servicio() { local t=$(ms); docker exec "$(cid servicio)" kill -TERM 1; sleep 2; registrar caida-servicio "$t" 8000; }
caida_broker()   { local t=$(ms); docker exec "$(cid mosquitto)" kill -TERM 1; sleep 2; registrar caida-broker "$t" 1883; }
ingesta_parada() { local t=$(ms); "$L" "$ARQ" stop ingesta; sleep 60; "$L" "$ARQ" start ingesta; registrar ingesta-parada "$t" 8001; }
reinicio_total() { local t=$(ms); "$L" "$ARQ" restart; registrar reinicio-total "$t" 8000; }

case "$ESC" in
  caida-servicio) caida_servicio ;;
  caida-broker)   caida_broker ;;
  ingesta-parada) ingesta_parada ;;
  reinicio-total) reinicio_total ;;
  todos) caida_servicio; sleep 120; caida_broker; sleep 120; ingesta_parada; sleep 120; reinicio_total ;;
  *) echo "Escenario desconocido: $ESC" >&2; exit 1 ;;
esac
