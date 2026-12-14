#!/usr/bin/env bash
# Despliega UNA arquitectura con la configuración común.
#   deploy/levantar.sh cloud|fog|hibrida [up|down|config|ps] [--perfil laboratorio]
# Ejemplos:
#   deploy/levantar.sh cloud up          (en la EC2)
#   deploy/levantar.sh fog up            (en el servidor HP)
#   deploy/levantar.sh hibrida up        (en el servidor HP, con S3)
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
ARQ="${1:?uso: levantar.sh cloud|fog|hibrida [accion]}"; ACCION="${2:-up}"; shift $(( $# >= 2 ? 2 : 1 ))
[ -f "$DIR/arquitecturas/$ARQ.env" ] || { echo "Arquitectura desconocida: $ARQ" >&2; exit 1; }

if [ "$ACCION" = "up" ] && { [ -z "${MQTT_USUARIO:-}" ] || [ -z "${MQTT_CLAVE:-}" ]; }; then
  echo "Falta exportar MQTT_USUARIO y MQTT_CLAVE (las entrega el docente)." >&2; exit 1
fi
export MQTT_USUARIO="${MQTT_USUARIO:-sin-definir}" MQTT_CLAVE="${MQTT_CLAVE:-sin-definir}"
ARCHIVOS=(-f "$DIR/base.yml")
[ "$ARQ" = "hibrida" ] && ARCHIVOS+=(-f "$DIR/hibrida.yml")
PERFILES=()
if [ "${1:-}" = "--perfil" ]; then PERFILES=(--profile "$2"); shift 2; fi

CMD=(docker compose --project-directory "$DIR" --env-file "$DIR/comun.env" \
     --env-file "$DIR/arquitecturas/$ARQ.env" "${ARCHIVOS[@]}" "${PERFILES[@]}")
# Registro de despliegues para las métricas DORA (resultados/dora/despliegues.csv).
registrar_despliegue() {
  local reg="$DIR/../resultados/dora/despliegues.csv" ini="$1" res="fallo" fin
  mkdir -p "$(dirname "$reg")"
  [ -f "$reg" ] || echo "ts_inicio,ts_fin,arquitectura,commit,autor,resultado" > "$reg"
  for _ in $(seq 1 60); do   # el despliegue cuenta como exitoso si /salud responde en 2 min
    if curl -fsS --max-time 2 "http://localhost:${PUERTO_SERVICIO:-8000}/salud" 2>/dev/null | grep -q '"ok"' &&
       curl -fsS --max-time 2 "http://localhost:${PUERTO_INGESTA:-8001}/salud" 2>/dev/null | grep -q '"ok"'; then
      res="exito"; break
    fi
    sleep 2
  done
  fin=$(date -Is)
  echo "$ini,$fin,$ARQ,$(git -C "$DIR" rev-parse --short HEAD 2>/dev/null || echo sin-git),$(git -C "$DIR" config user.name 2>/dev/null || whoami),$res" >> "$reg"
  echo "Despliegue $res (registrado en resultados/dora/despliegues.csv)"
}

case "$ACCION" in
  up)     INICIO=$(date -Is); "${CMD[@]}" up -d --build "$@" || true; registrar_despliegue "$INICIO" ;;
  down)   "${CMD[@]}" down ;;
  *)      "${CMD[@]}" "$ACCION" "$@" ;;   # config, ps, logs, ... (con sus opciones)
esac
