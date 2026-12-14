"""Sincronizador fog → nube de la arquitectura híbrida (patrón outbox).

Lee del almacén local las lecturas con sincronizado=0, las sube a S3 en lotes
JSON Lines comprimidos y solo entonces las marca como sincronizadas. Si la nube no
responde, reintenta con retroceso exponencial y jitter; nada se pierde porque el
almacén local es la fuente de verdad.

Variables de entorno:
    DB_PATH            /datos/lecturas.db (volumen compartido con la ingesta)
    S3_BUCKET          agrismart-lecturas
    S3_PREFIJO         hibrida/
    S3_ENDPOINT_URL    (opcional) p. ej. http://minio:9000 para el laboratorio
    INTERVALO_S        5
    LOTE               500
"""

from __future__ import annotations

import gzip
import json
import logging
import os
import random
import time

import boto3
from botocore.config import Config
from prometheus_client import Counter, Gauge, start_http_server

from .almacen import Almacen

log = logging.getLogger("sincronizador")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

SUBIDAS = Counter("sync_lotes_total", "Lotes subidos a la nube", ["resultado"])
FILAS = Counter("sync_lecturas_total", "Lecturas sincronizadas")
PEND = Gauge("sync_pendientes", "Lecturas pendientes de sincronizar")


def serializar_lote(filas: list[tuple]) -> bytes:
    lineas = (json.dumps({"corrida": f[0], "nodo": f[1], "seq": f[2], "ts": f[3],
                          "ts_fog": f[4], "valores": json.loads(f[5])}, separators=(",", ":"))
              for f in filas)
    return gzip.compress(("\n".join(lineas) + "\n").encode())


def clave_objeto(prefijo: str, filas: list[tuple]) -> str:
    primera, ultima = filas[0], filas[-1]
    return f"{prefijo}{primera[0]}/{primera[4]}-{ultima[4]}-{len(filas)}.jsonl.gz"


def ciclo(almacen: Almacen, s3, bucket: str, prefijo: str, lote: int) -> int:
    """Sube un lote. Devuelve el número de lecturas sincronizadas (0 si no había)."""
    filas = almacen.pendientes(lote)
    if not filas:
        return 0
    s3.put_object(Bucket=bucket, Key=clave_objeto(prefijo, filas), Body=serializar_lote(filas),
                  ContentType="application/x-ndjson", ContentEncoding="gzip")
    almacen.marcar_sincronizadas([(f[0], f[1], f[2]) for f in filas])
    return len(filas)


def main():
    almacen = Almacen(os.getenv("DB_PATH", "/datos/lecturas.db"))
    bucket = os.getenv("S3_BUCKET", "agrismart-lecturas")
    prefijo = os.getenv("S3_PREFIJO", "hibrida/")
    intervalo = float(os.getenv("INTERVALO_S", "5"))
    lote = int(os.getenv("LOTE", "500"))
    s3 = boto3.client("s3", endpoint_url=os.getenv("S3_ENDPOINT_URL") or None,
                      config=Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 1}))
    start_http_server(int(os.getenv("PUERTO_METRICAS", "8002")))

    espera = intervalo
    while True:
        try:
            total = 0
            while (n := ciclo(almacen, s3, bucket, prefijo, lote)) > 0:
                total += n
                FILAS.inc(n)
                SUBIDAS.labels("ok").inc()
            if total:
                log.info("Sincronizadas %d lecturas", total)
            espera = intervalo
        except Exception as e:  # sin conexión con la nube: retroceso exponencial con jitter
            SUBIDAS.labels("error").inc()
            espera = min(60.0, espera * 2) * random.uniform(0.8, 1.2)
            log.warning("Nube no disponible (%s); reintento en %.1f s", type(e).__name__, espera)
        PEND.set(almacen.contar_pendientes())
        time.sleep(espera)


if __name__ == "__main__":
    main()
