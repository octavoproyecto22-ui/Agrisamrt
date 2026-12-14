#!/usr/bin/env bash
# Registra el entorno de un host (EC2 o servidor HP) antes de un bloque de corridas.
# Los límites de Docker igualan CPU y memoria asignadas, pero no el modelo de CPU:
# esta ficha documenta esa diferencia en las evidencias del grupo.
#   herramientas/registrar_host.sh > resultados/hosts/$(hostname).txt
echo "fecha:        $(date -Is)"
echo "host:         $(hostname)"
echo "so:           $(. /etc/os-release && echo "$PRETTY_NAME")"
echo "kernel:       $(uname -r)"
echo "cpu:          $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | xargs)"
echo "nucleos:      $(nproc)"
echo "memoria:      $(free -h | awk '/Mem:/ {print $2}')"
echo "docker:       $(docker --version)"
echo "compose:      $(docker compose version --short)"
echo "reloj (NTP):  $(timedatectl show -p NTPSynchronized --value 2>/dev/null || echo 'verificar chrony')"
for img in agrismart/servicio-zonas:1.0.0 agrismart/ingesta:1.0.0; do
  echo "imagen:       $img  $(docker image inspect --format '{{.Id}}' "$img" 2>/dev/null || echo 'no construida')"
done
