"""Endpoints de replicacion de usuarios (solo en AWS; el servidor fisico es quien inicia, desde el replicador).

  GET  /v1/sync/usuarios/estado     huella del estado (para saber si hay algo que intercambiar)
  GET  /v1/sync/usuarios/todos      usuarios + marcas de borrado
  POST /v1/sync/usuarios/replicar   aplica los usuarios/borrados que manda el servidor fisico

Cada peticion debe venir firmada (ver usuarios_comun) y cada respuesta sale firmada. Si AUTH_SECRET no esta
configurado devuelven 503: la replicacion queda apagada en vez de aceptar peticiones sin autenticar.
Funcionan en cualquier modo (activo/standby): replicar no es una escritura de la app.
"""
import json

from fastapi import APIRouter, HTTPException, Request, Response

import auth
from usuarios_comun import DDL_BORRADOS, aplicar_todo, firmar, leer_todo, resumen, verificar

router = APIRouter()


def _autenticar(request: Request, cuerpo: bytes) -> tuple[bytes, str]:
    secreto = auth.secreto_replica()
    if secreto is None:
        raise HTTPException(503, "AUTH_SECRET no esta configurado: la replicacion de usuarios esta apagada")
    ts = request.headers.get("x-replica-ts")
    if not verificar(secreto, ts, request.headers.get("x-replica-firma"), request.method, request.url.path, cuerpo):
        raise HTTPException(401, "Firma de replicacion invalida o vencida")
    return secreto, ts


def _responder(secreto: bytes, ts: str, request: Request, datos: dict) -> Response:
    cuerpo = json.dumps(datos, separators=(",", ":")).encode()
    return Response(content=cuerpo, media_type="application/json",
                    headers={"X-Replica-Firma": firmar(secreto, ts, "RESP", request.url.path, cuerpo)})


@router.get("/v1/sync/usuarios/estado")
async def estado(request: Request):
    secreto, ts = _autenticar(request, b"")
    auth._asegurar()
    with auth.conectar() as con, con.cursor() as cur:
        cur.execute(DDL_BORRADOS)
        usuarios, borrados = leer_todo(cur)
    return _responder(secreto, ts, request, {"resumen": resumen(usuarios, borrados)})


@router.get("/v1/sync/usuarios/todos")
async def todos(request: Request):
    secreto, ts = _autenticar(request, b"")
    auth._asegurar()
    with auth.conectar() as con, con.cursor() as cur:
        usuarios, borrados = leer_todo(cur)
    return _responder(secreto, ts, request, {"usuarios": usuarios, "borrados": borrados})


@router.post("/v1/sync/usuarios/replicar")
async def replicar(request: Request):
    cuerpo = await request.body()
    secreto, ts = _autenticar(request, cuerpo)
    try:
        datos = json.loads(cuerpo)
        entrantes, marcas = list(datos["usuarios"]), list(datos["borrados"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, "Cuerpo invalido") from None
    auth._asegurar()
    with auth.conectar() as con, con.cursor() as cur:
        res = aplicar_todo(cur, entrantes, marcas)
        usuarios, borrados = leer_todo(cur)
    return _responder(secreto, ts, request, {"resultado": dict(res), "resumen": resumen(usuarios, borrados)})
