#!/bin/bash
# Ejecutado como root en Amazon Linux 2023 por el UserData del stack.
set -Eeuo pipefail
umask 077
APP_ROOT=/opt/agrismart-replica
DEPLOY_MODE="${1:-completa}"
case "$DEPLOY_MODE" in cloud|completa) ;; *) exit 2 ;; esac

systemctl enable --now docker
systemctl enable --now amazon-ssm-agent
install -d -m 0755 /usr/local/lib/docker/cli-plugins
WORK_DIR=$(mktemp -d)
cd "$WORK_DIR"

# Version probada localmente. Verificar los assets oficiales antes de instalarlos.
COMPOSE_VERSION=v5.1.3
curl -fsSL --retry 5 "https://github.com/docker/compose/releases/download/$COMPOSE_VERSION/docker-compose-linux-x86_64" -o docker-compose-linux-x86_64
curl -fsSL --retry 5 "https://github.com/docker/compose/releases/download/$COMPOSE_VERSION/docker-compose-linux-x86_64.sha256" -o compose.sha256
COMPOSE_SHA=$(awk 'NR == 1 {print $1}' compose.sha256)
printf '%s  docker-compose-linux-x86_64\n' "$COMPOSE_SHA" | sha256sum -c -
install -m 0755 docker-compose-linux-x86_64 /usr/local/lib/docker/cli-plugins/docker-compose
if ! docker buildx version >/dev/null 2>&1; then
  BUILDX_VERSION=v0.27.0
  curl -fsSL --retry 5 "https://github.com/docker/buildx/releases/download/$BUILDX_VERSION/buildx-$BUILDX_VERSION.linux-amd64" -o "buildx-$BUILDX_VERSION.linux-amd64"
  curl -fsSL --retry 5 "https://github.com/docker/buildx/releases/download/$BUILDX_VERSION/checksums.txt" -o buildx-checksums.txt
  awk -v name="buildx-$BUILDX_VERSION.linux-amd64" '$2 == name || $2 == "*"name {print}' buildx-checksums.txt > buildx.sha256
  test -s buildx.sha256
  sha256sum -c buildx.sha256
  install -m 0755 "buildx-$BUILDX_VERSION.linux-amd64" /usr/local/lib/docker/cli-plugins/docker-buildx
fi
docker compose version
docker buildx version
cd "$APP_ROOT"
python3 Dokers/preparar.py --bind 0.0.0.0
chmod 600 Dokers/.env

PROFILE_ARGS=""
if [ "$DEPLOY_MODE" = completa ]; then
  PROFILE_ARGS="--profile fog --profile iot"
fi
cat > /etc/systemd/system/agrismart.service <<UNIT
[Unit]
Description=Replica AgriSmart con Docker Compose
Wants=network-online.target
After=network-online.target docker.service
Requires=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=$APP_ROOT
ExecStart=/usr/bin/docker compose --env-file Dokers/.env -f Dokers/compose.yaml $PROFILE_ARGS up -d --build --wait --wait-timeout 600
ExecStop=/usr/bin/docker compose --env-file Dokers/.env -f Dokers/compose.yaml $PROFILE_ARGS stop
TimeoutStartSec=2400
TimeoutStopSec=180

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now agrismart.service
curl -fsS http://127.0.0.1:8080/health
if [ "$DEPLOY_MODE" = completa ]; then
  python3 Dokers/verificar.py --fog http://127.0.0.1:8081 --iot
else
  python3 Dokers/verificar.py
fi
