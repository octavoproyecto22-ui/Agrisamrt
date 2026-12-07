"""Genera secretos para una replica nueva. Nunca sobrescribe un .env existente."""
import argparse
import os
from pathlib import Path
import secrets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1", help="0.0.0.0 en EC2 o para acceder desde la LAN")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("El puerto debe estar entre 1 y 65535")
    if args.bind not in ("127.0.0.1", "0.0.0.0"):
        parser.error("--bind debe ser 127.0.0.1 o 0.0.0.0")
    target = Path(__file__).resolve().parent / ".env"
    if target.exists():
        print("Se conserva Dokers/.env existente. Editalo si necesitas cambiar puertos o direcciones.")
        return
    values = {"BIND_IP": args.bind, "PUBLIC_PORT": str(args.port), "FOG_PORT": "8081",
              "IOT_BIND_IP": "127.0.0.1", "MODO": "auto", "UMBRAL_S": "45",
              "ADMIN_INICIAL_USUARIO": "admin"}
    for key in ("POSTGRES_PASSWORD", "AUTH_SECRET", "LATIDO_TOKEN", "ADMIN_INICIAL_CLAVE",
                "CHIRPSTACK_DB_PASSWORD", "CHIRPSTACK_API_SECRET", "REDIS_PASSWORD",
                "MQTT_PASS_CHIRPSTACK", "MQTT_PASS_GWBRIDGE", "MQTT_PASS_ADAPTER",
                "MQTT_PASS_INGEST", "MQTT_PASS_SIMULADOR"):
        values[key] = secrets.token_hex(32)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
        out.write("# Generado para esta replica; no compartir ni subir a Git.\n")
        out.writelines(f"{key}={value}\n" for key, value in values.items())
    print("Creado Dokers/.env con secretos nuevos. La clave de admin esta en ADMIN_INICIAL_CLAVE.")


if __name__ == "__main__":
    main()
