#!/usr/bin/env bash
# Fase 1 · Caos controlado sobre la INFRAESTRUCTURA (mismas fallas y esperas en los tres).
# Se ejecuta EN el servidor mientras en el laboratorio corre la sonda:
#   python pruebas/sre/sondeo_slo.py --arq <arq> --base http://100.x.y.z --puertos 8000 --tcp 1883 \
#          --slo pruebas/infra/slo_infra.json --duracion-min 30 --salida resultados/infra/<arq>/sre_caos
#   pruebas/infra/caos_infra.sh <arq> todos
# Escenarios: caida-servicio, caida-broker, reinicio-total (el reboot del servidor se hace a mano).
# Salida: resultados/infra/<arq>/caos.csv
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"; ARQ="${1:?arquitectura}"; ESC="${2:?escenario}"
L="$RAIZ/deploy/levantar_infra.sh"; OUT="$RAIZ/resultados/infra/$ARQ"; mkdir -p "$OUT"
CSV="$OUT/caos.csv"; [ -f "$CSV" ] || echo "escenario,ts_falla_ms,ts_recuperado_ms,restauracion_s,resultado" > "$CSV"
ms() { date +%s%3N; }
cid() { "$L" "$ARQ" ps -q "$1"; }
responde() {
  if [ "$1" = "1883" ]; then (exec 3<>/dev/tcp/127.0.0.1/1883) 2>/dev/null
  else curl -fsS --max-time 2 "http://localhost:$1/salud" 2>/dev/null | grep -q '"ok"'; fi
}
registrar() {
  local fin=$(( $(date +%s) + 300 ))
  while [ "$(date +%s)" -lt "$fin" ]; do
    if responde "$3"; then local t=$(ms); echo "$1,$2,$t,$(( (t - $2) / 1000 )),ok" | tee -a "$CSV"; return; fi
    sleep 1
  done
  echo "$1,$2,,,no_recupero" | tee -a "$CSV"
}
caida_servicio() { local t=$(ms); docker exec "$(cid banco)" kill -TERM 1; sleep 2; registrar caida-servicio "$t" 8000; }
caida_broker()   { local t=$(ms); docker exec "$(cid mosquitto)" kill -TERM 1; sleep 2; registrar caida-broker "$t" 1883; }
reinicio_total() { local t=$(ms); "$L" "$ARQ" restart; registrar reinicio-total "$t" 8000; }
case "$ESC" in
  caida-servicio) caida_servicio ;;
  caida-broker)   caida_broker ;;
  reinicio-total) reinicio_total ;;
  todos) caida_servicio; sleep 120; caida_broker; sleep 120; reinicio_total ;;
  *) echo "Escenario desconocido: $ESC" >&2; exit 1 ;;
esac
