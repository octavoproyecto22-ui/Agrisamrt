#!/usr/bin/env bash
# Rendimiento del servidor: CPU, memoria y disco, con los MISMOS parámetros en los tres.
# Se ejecuta EN el servidor:  pruebas/infra/host_bench.sh <cloud|fog|hibrida>
# Requiere: sudo apt -y install sysbench fio jq
# Salida: resultados/infra/<arq>/host_bench.json
set -euo pipefail
ARQ="${1:?arquitectura}"; RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$RAIZ/resultados/infra/$ARQ"; mkdir -p "$OUT"; TMP=$(mktemp -d)
echo "CPU (sysbench, 2 hilos, 60 s)..."
CPU=$(sysbench cpu --threads=2 --time=60 run | awk '/events per second/ {print $4}')
echo "Memoria (sysbench, 2 hilos, 10 GB)..."
MEM=$(sysbench memory --threads=2 --memory-total-size=10G run | awk -F'[()]' '/MiB transferred/ {print $2}' | awk '{print $1}')
echo "Disco aleatorio 4K (fio, 60 s)..."
fio --name=aleatorio --filename="$TMP/prueba" --size=1G --rw=randrw --bs=4k --iodepth=16 \
    --ioengine=libaio --direct=1 --runtime=60 --time_based --output-format=json > "$TMP/fio1.json"
echo "Disco secuencial 1M (fio, 30 s)..."
fio --name=secuencial --filename="$TMP/prueba" --size=1G --rw=write --bs=1M --iodepth=8 \
    --ioengine=libaio --direct=1 --runtime=30 --time_based --output-format=json > "$TMP/fio2.json"
jq -n --arg arq "$ARQ" --arg cpu "$CPU" --arg mem "$MEM" \
  --slurpfile a "$TMP/fio1.json" --slurpfile b "$TMP/fio2.json" '{
    arquitectura: $arq, fecha: (now | todate),
    cpu_eventos_por_s: ($cpu | tonumber),
    memoria_mib_por_s: ($mem | tonumber),
    disco_aleatorio_iops_lectura: ($a[0].jobs[0].read.iops | floor),
    disco_aleatorio_iops_escritura: ($a[0].jobs[0].write.iops | floor),
    disco_aleatorio_latencia_p95_ms: (($a[0].jobs[0].read.clat_ns.percentile["95.000000"] // 0) / 1e6),
    disco_secuencial_mb_por_s: (($b[0].jobs[0].write.bw_bytes // 0) / 1e6 | floor)
  }' | tee "$OUT/host_bench.json"
rm -rf "$TMP"
