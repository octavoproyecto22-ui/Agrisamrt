#!/usr/bin/env bash
# FASE 1 · Despliega la INFRAESTRUCTURA de una arquitectura (sin el sistema AgriSmart).
#   deploy/levantar_infra.sh cloud|fog|hibrida [up|down|ps|logs|restart|config ...]
# Usa la misma configuración común (comun.env) que tendrá el sistema en la Fase 2.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
ARQ="${1:?uso: levantar_infra.sh cloud|fog|hibrida [accion]}"; ACCION="${2:-up}"; shift $(( $# >= 2 ? 2 : 1 ))
[ -f "$DIR/arquitecturas/$ARQ.env" ] || { echo "Arquitectura desconocida: $ARQ" >&2; exit 1; }
if [ "$ACCION" = "up" ] && { [ -z "${MQTT_USUARIO:-}" ] || [ -z "${MQTT_CLAVE:-}" ]; }; then
  echo "Falta exportar MQTT_USUARIO y MQTT_CLAVE (las entrega el docente)." >&2; exit 1
fi
export MQTT_USUARIO="${MQTT_USUARIO:-sin-definir}" MQTT_CLAVE="${MQTT_CLAVE:-sin-definir}"

CMD=(docker compose --project-directory "$DIR" --env-file "$DIR/comun.env" \
     --env-file "$DIR/arquitecturas/$ARQ.env" -f "$DIR/infra.yml")

# Registro de despliegues para DORA (resultados/dora/despliegues_infra.csv).
registrar_despliegue() {
  local reg="$DIR/../resultados/dora/despliegues_infra.csv" ini="$1" res="fallo"
  mkdir -p "$(dirname "$reg")"
  [ -f "$reg" ] || echo "ts_inicio,ts_fin,arquitectura,commit,autor,resultado" > "$reg"
  for _ in $(seq 1 60); do
    if curl -fsS --max-time 2 "http://localhost:8000/salud" 2>/dev/null | grep -q '"ok"' &&
       (exec 3<>/dev/tcp/127.0.0.1/1883) 2>/dev/null; then res="exito"; break; fi
    sleep 2
  done
  echo "$ini,$(date -Is),$ARQ,$(git -C "$DIR" rev-parse --short HEAD 2>/dev/null || echo sin-git),$(git -C "$DIR" config user.name 2>/dev/null || whoami),$res" >> "$reg"
  echo "Despliegue $res (registrado en resultados/dora/despliegues_infra.csv)"
}

case "$ACCION" in
  up) INICIO=$(date -Is); "${CMD[@]}" up -d --build "$@" || true; registrar_despliegue "$INICIO" ;;
  *)  "${CMD[@]}" "$ACCION" "$@" ;;
esac
