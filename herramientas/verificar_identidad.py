"""Verifica que las tres arquitecturas producen zonas idénticas .

Envía el mismo archivo de celdas al servicio de cada arquitectura y compara la versión,
el hash del resultado, los tamaños de zona y la silueta. Termina con código 1 si hay
alguna diferencia; se ejecuta en la revisión conjunta de los tres grupos.

Uso:
  python herramientas/verificar_identidad.py datos/celdas_*.json \
      --url cloud=http://IP_EC2:8000 --url fog=http://IP_HP:8000 --url hibrida=http://IP_HP2:8000
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path


def enviar(url: str, cuerpo: bytes) -> dict:
    req = urllib.request.Request(f"{url}/trabajos", data=cuerpo, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("archivos", nargs="+", type=Path)
    ap.add_argument("--url", action="append", required=True, help="nombre=url (repetir)")
    a = ap.parse_args()
    destinos = dict(u.split("=", 1) for u in a.url)

    todo_ok = True
    for archivo in a.archivos:
        cuerpo = archivo.read_bytes()
        res = {n: enviar(u, cuerpo) for n, u in destinos.items()}
        claves = {n: (r["version_servicio"], r["hash_resultado"], tuple(r["tamanos"]), r["silueta"])
                  for n, r in res.items()}
        iguales = len(set(claves.values())) == 1
        todo_ok &= iguales
        print(f"{archivo.name}: {'IDÉNTICAS' if iguales else 'DIFERENTES'}")
        for n, (v, h, t, s) in claves.items():
            print(f"   {n:8s} v{v}  hash={h[:16]}  tamaños={list(t)}  silueta={s}")
    sys.exit(0 if todo_ok else 1)


if __name__ == "__main__":
    main()
