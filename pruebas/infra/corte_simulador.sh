#!/usr/bin/env bash
# Carga MQTT y corte de red con el GATEWAY SIMULADO (sin sensores y sin el sistema).
# Se ejecuta en el COMPUTADOR DEL LABORATORIO, con Docker y con MQTT_USUARIO / MQTT_CLAVE exportadas.
#
#   pruebas/infra/corte_simulador.sh <cloud|fog|hibrida> <IP_broker> carga      200 nodos, 10 min, sin cortes
#   pruebas/infra/corte_simulador.sh <cloud|fog|hibrida> <IP_broker> corte60    10 nodos, corte de 60 s
#   pruebas/infra/corte_simulador.sh <cloud|fog|hibrida> <IP_broker> corte300   10 nodos, corte de 300 s
#
# El gateway simulado se comporta como el firmware: en Cloud y Fog pierde lo que no puede enviar
# (modo volatil); en la Híbrida guarda y reenvía (modo persistente). El corte se aplica con tc netem
# solo al contenedor del gateway. Las lecturas que llegan al broker las registra contador_mqtt.py.
# Salida: resultados/infra/<arq>/<prueba>/  (enviados.csv, recibidos.csv, eventos_corte.csv, comparacion.json)
set -euo pipefail
ARQ="${1:?arquitectura}"; IP="${2:?IP del broker}"; PRUEBA="${3:?carga|corte60|corte300}"
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
: "${MQTT_USUARIO:?exportar MQTT_USUARIO}" "${MQTT_CLAVE:?exportar MQTT_CLAVE}"
case "$ARQ" in hibrida) MODO=persistente ;; cloud|fog) MODO=volatil ;; *) echo "arquitectura?" >&2; exit 1 ;; esac
case "$PRUEBA" in
  carga)    NODOS=200; DUR=600; CORTE=0 ;;
  corte60)  NODOS=10;  DUR=300; CORTE=60 ;;
  corte300) NODOS=10;  DUR=540; CORTE=300 ;;
  *) echo "prueba?" >&2; exit 1 ;;
esac
CORRIDA="$PRUEBA-$ARQ-$(date +%s)"
OUT="$RAIZ/resultados/infra/$ARQ/$PRUEBA"; mkdir -p "$OUT"
EV="$OUT/eventos_corte.csv"; echo "ts_ms,evento" > "$EV"
GW="gw-$CORRIDA"

docker build -q -t agrismart/gateway-sim:1.0.0 "$RAIZ/edge/simulador" >/dev/null
python3 "$RAIZ/herramientas/contador_mqtt.py" --broker "$IP" --corrida "$CORRIDA" \
  --duracion-s $((DUR + 200)) --salida "$OUT/recibidos.csv" > "$OUT/contador.log" 2>&1 &
PID_CONT=$!
sleep 3
docker run -d --name "$GW" --cap-add NET_ADMIN -e MQTT_USUARIO -e MQTT_CLAVE -v "$OUT:/salida" \
  agrismart/gateway-sim:1.0.0 --broker "$IP" --corrida "$CORRIDA" --modo "$MODO" --nodos "$NODOS" \
  --intervalo-s 1 --duracion-s "$DUR" --espera-final-s 180 --salida /salida --cola /salida/cola.db >/dev/null
echo "Corrida $CORRIDA ($MODO, $NODOS nodos, $DUR s)"

if [ "$CORTE" -gt 0 ]; then
  sleep 60
  echo "$(date +%s%3N),inicio_corte" >> "$EV"; echo "Corte de red de $CORTE s..."
  docker exec "$GW" tc qdisc add dev eth0 root netem loss 100%
  sleep "$CORTE"
  docker exec "$GW" tc qdisc del dev eth0 root
  echo "$(date +%s%3N),fin_corte" >> "$EV"; echo "Red restablecida."
fi

docker wait "$GW" >/dev/null; docker rm "$GW" >/dev/null
sleep 10; kill "$PID_CONT" 2>/dev/null || true; wait "$PID_CONT" 2>/dev/null || true
python3 "$RAIZ/herramientas/comparar_lecturas.py" --recibidos "$OUT/recibidos.csv" \
  --enviados "$OUT/enviados.csv" --eventos "$EV" --salida "$OUT/comparacion.json"
