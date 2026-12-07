#!/bin/sh
set -eu
estado=""
while true; do
  nuevo=local-caido
  if curl -fsS -m 3 "$LOCAL" 2>/dev/null | grep -Eq '"base_datos"[[:space:]]*:[[:space:]]*true'; then
    nuevo=sin-nube
    if curl -fsS -m 5 -o /dev/null -X POST "$DESTINO/v1/sync/latido" \
      -H 'Content-Type: application/json' -H "X-Latido-Token: $LATIDO_TOKEN" \
      -d '{"servidor":"edge"}' 2>/dev/null; then
      nuevo=ok
    fi
  fi
  if [ "$nuevo" != "$estado" ]; then
    echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) latido: $nuevo"
    estado="$nuevo"
  fi
  sleep "${CADA:-10}"
done
