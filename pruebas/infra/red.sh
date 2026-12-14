#!/usr/bin/env bash
# Red entre el laboratorio y el servidor: latencia, variación, pérdida y ancho de banda.
# Se ejecuta en el COMPUTADOR DEL LABORATORIO (por Tailscale), igual para los tres:
#   pruebas/infra/red.sh <cloud|fog|hibrida> <IP_tailscale>
# Requiere: sudo apt -y install iputils-ping iperf3 jq   (el servidor ya corre iperf3 en el puerto 5201)
# Salida: resultados/infra/<arq>/red.json
set -euo pipefail
ARQ="${1:?arquitectura}"; IP="${2:?IP del servidor}"; RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$RAIZ/resultados/infra/$ARQ"; mkdir -p "$OUT"
echo "Ping (200 paquetes, 0,2 s)..."
P=$(ping -c 200 -i 0.2 -q "$IP")
PERD=$(echo "$P" | awk -F', ' '/packet loss/ {print $3}' | tr -d '% packetloss')
read -r MIN AVG MAX MDEV < <(echo "$P" | awk -F'[=/ ]+' '/rtt|round-trip/ {print $(NF-4), $(NF-3), $(NF-2), $(NF-1)}')
echo "iperf3 subida y bajada (20 s cada una)..."
SUB=$(iperf3 -c "$IP" -t 20 -J | jq '.end.sum_received.bits_per_second / 1e6')
BAJ=$(iperf3 -c "$IP" -t 20 -R -J | jq '.end.sum_received.bits_per_second / 1e6')
jq -n --arg arq "$ARQ" --arg ip "$IP" --arg p "$PERD" --arg min "$MIN" --arg avg "$AVG" --arg max "$MAX" \
  --arg mdev "$MDEV" --arg s "$SUB" --arg b "$BAJ" '{arquitectura:$arq, destino:$ip, fecha:(now|todate),
  ping_perdida_pct:($p|tonumber), rtt_min_ms:($min|tonumber), rtt_prom_ms:($avg|tonumber), rtt_max_ms:($max|tonumber),
  jitter_mdev_ms:($mdev|tonumber), subida_mbps:($s|tonumber|.*10|round/10), bajada_mbps:($b|tonumber|.*10|round/10)}' \
  | tee "$OUT/red.json"
