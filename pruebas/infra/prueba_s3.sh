#!/usr/bin/env bash
# Solo HÍBRIDA · Prueba del bucket S3 con las credenciales del usuario agrismart-sincronizador.
# Se ejecuta en el servidor HP de la Híbrida (Docker), con AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
# S3_BUCKET y AWS_DEFAULT_REGION exportadas.
#   1. Sube 50 archivos de 1 MB a hibrida/prueba/ y mide tiempo y fallos.
#   2. Comprueba el mínimo privilegio: listar y descargar DEBEN ser rechazados (AccessDenied).
# Salida: resultados/infra/hibrida/s3.json
set -euo pipefail
: "${AWS_ACCESS_KEY_ID:?}" "${AWS_SECRET_ACCESS_KEY:?}" "${S3_BUCKET:?}" "${AWS_DEFAULT_REGION:?}"
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"; OUT="$RAIZ/resultados/infra/hibrida"; mkdir -p "$OUT"
TMP=$(mktemp -d); for i in $(seq -w 1 50); do head -c 1048576 /dev/urandom > "$TMP/archivo_$i.bin"; done
aws() { docker run --rm -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_DEFAULT_REGION -v "$TMP:/datos" amazon/aws-cli "$@"; }
OK=0; FALLOS=0; INI=$(date +%s%3N)
for f in "$TMP"/archivo_*.bin; do
  n=$(basename "$f")
  if aws s3 cp "/datos/$n" "s3://$S3_BUCKET/hibrida/prueba/$n" --only-show-errors; then OK=$((OK+1)); else FALLOS=$((FALLOS+1)); fi
done
FIN=$(date +%s%3N)
SAL_L=$(aws s3 ls "s3://$S3_BUCKET/" 2>&1 || true)
SAL_B=$(aws s3 cp "s3://$S3_BUCKET/hibrida/prueba/archivo_01.bin" /datos/x 2>&1 || true)
if echo "$SAL_L" | grep -qE "AccessDenied|403|Forbidden"; then LISTAR=rechazado; else LISTAR=PERMITIDO; fi
if echo "$SAL_B" | grep -qE "AccessDenied|403|Forbidden"; then BAJAR=rechazado; else BAJAR=PERMITIDO; fi
SEG=$(awk "BEGIN {print ($FIN-$INI)/1000}")
cat > "$OUT/s3.json" <<JSON
{
  "subidos": $OK,
  "fallidos": $FALLOS,
  "segundos": $SEG,
  "mb_por_s": $(awk "BEGIN {printf \"%.2f\", $OK/$SEG}"),
  "listar_bucket": "$LISTAR",
  "descargar_objeto": "$BAJAR",
  "minimo_privilegio_correcto": $([ "$LISTAR" = rechazado ] && [ "$BAJAR" = rechazado ] && echo true || echo false)
}
JSON
cat "$OUT/s3.json"; rm -rf "$TMP"
