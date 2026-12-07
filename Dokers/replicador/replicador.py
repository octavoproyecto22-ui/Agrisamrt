"""Replicador de notas entre el servidor fisico y AWS (corre en el servidor fisico, solo sale hacia AWS).

Cada ciclo:
  1) baja: pide a AWS las notas nuevas (/v1/sync/pull) y las aplica en la BD local con la regla comun
  2) sube: manda a AWS (/v1/sync/replicar) las notas locales cambiadas desde el ultimo cursor
Los cursores se guardan en un archivo; se retroceden unos segundos en cada ciclo (aplicar es idempotente).

Ademas, si AUTH_SECRET esta definido (el mismo valor que en AWS), replica la tabla de usuarios: compara una huella
con la de AWS y, solo si difieren, baja y sube los usuarios (peticiones firmadas; ver usuarios_comun.py). Un fallo
en ese paso se registra y no frena la replicacion de notas.
"""
import json
import logging
import os
import random
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import psycopg
from psycopg.rows import dict_row

from replica_comun import aplicar_fila, fila_a_json
from usuarios_comun import DDL_BORRADOS, aplicar_todo, firmar, leer_todo, resumen, verificar

DSN = os.environ["DATABASE_URL"]
NUBE = os.environ["CLOUD_API_URL"].rstrip("/")
CADA = float(os.environ.get("CADA_S", "10"))
SOLAPE = timedelta(seconds=float(os.environ.get("SOLAPE_S", "3")))
ARCHIVO = os.environ.get("ESTADO", "/estado/estado.json")
CABECERAS = {"X-Latido-Token": os.environ["LATIDO_TOKEN"]} if os.environ.get("LATIDO_TOKEN") else {}
SECRETO = os.environ.get("AUTH_SECRET", "").strip().encode()
CERO = str(uuid.UUID(int=0))
EPOCA = "1970-01-01T00:00:00+00:00"

logging.basicConfig(level=logging.INFO, format="%(asctime)s replicador %(levelname)s %(message)s")
log = logging.getLogger("replicador")
logging.getLogger("httpx").setLevel(logging.WARNING)      # una linea por peticion cada ciclo seria ruido


def cargar() -> dict:
    try:
        with open(ARCHIVO) as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def guardar(est: dict):
    tmp = ARCHIVO + ".tmp"
    with open(tmp, "w") as f:
        json.dump(est, f)
    os.replace(tmp, ARCHIVO)


def retroceder(ts: str) -> str:
    return (datetime.fromisoformat(ts.replace("Z", "+00:00")) - SOLAPE).isoformat()


def bajar(con, cli, est) -> int:
    """AWS -> local. Devuelve cuantas filas cambiaron aqui."""
    cur_est = est.get("aws") or {"ts": EPOCA, "id": CERO}
    ts, id_ = retroceder(cur_est["ts"]), CERO
    cambios = 0
    while True:
        r = cli.get(NUBE + "/v1/sync/pull", params={"ts": ts, "id": id_, "limite": 500}, headers=CABECERAS)
        r.raise_for_status()
        d = r.json()
        with con.transaction(), con.cursor() as cur:
            for fila in d["cambios"]:
                res = aplicar_fila(cur, fila_a_json(fila), "aws")
                if res in ("insertada", "actualizada", "conflicto_gana_remoto", "conflicto_gana_local"):
                    cambios += 1
                    log.info("bajar %s nota %s -> %s", res, str(fila["id"])[:8], fila["texto"][:25])
                if res == "omitida":
                    log.warning("nota %s omitida: su celda no existe aqui", str(fila["id"])[:8])
        if d["cursor"]:
            ts, id_ = d["cursor"]["ts"], d["cursor"]["id"]
            est["aws"] = {"ts": ts, "id": id_}
        if not d["hay_mas"]:
            return cambios


def subir(con, cli, est) -> int:
    """local -> AWS. Devuelve cuantas filas se enviaron."""
    cur_est = est.get("local") or {"ts": EPOCA, "id": CERO}
    ts, id_ = retroceder(cur_est["ts"]), CERO
    enviadas = 0
    while True:
        with con.cursor() as cur:
            cur.execute("SELECT id, celda_id, texto, autor, version, borrado, creado_en, actualizado_en, sync_ts "
                        "FROM notas_campo WHERE (sync_ts, id) > (%s::timestamptz, %s::uuid) "
                        "ORDER BY sync_ts, id LIMIT 200", (ts, id_))
            filas = cur.fetchall()
        con.commit()
        if not filas:
            return enviadas
        r = cli.post(NUBE + "/v1/sync/replicar", json={"origen": "edge", "filas": [fila_a_json(f) for f in filas]},
                     headers=CABECERAS)
        r.raise_for_status()
        for x in r.json()["resultados"]:
            if x["estado"] not in ("igual",):
                log.info("subir %s nota %s", x["estado"], x["id"][:8])
        ultimo = filas[-1]
        ts, id_ = ultimo["sync_ts"].isoformat(), str(ultimo["id"])
        est["local"] = {"ts": ts, "id": id_}
        enviadas += len(filas)
        if len(filas) < 200:
            return enviadas


_aviso_apagado = False


class ErrorUsuarios(Exception):
    pass


def _firmado(cli, metodo: str, ruta: str, datos: dict | None = None) -> dict | None:
    """Peticion firmada a AWS; verifica tambien la firma de la respuesta. None = AWS tiene la replicacion apagada."""
    cuerpo = json.dumps(datos, separators=(",", ":")).encode() if datos is not None else b""
    ts = str(int(time.time()))
    r = cli.request(metodo, NUBE + ruta, content=cuerpo,
                    headers={"X-Replica-Ts": ts, "X-Replica-Firma": firmar(SECRETO, ts, metodo, ruta, cuerpo),
                             "Content-Type": "application/json"})
    if r.status_code in (404, 503):                 # AWS aun sin la version nueva o sin AUTH_SECRET
        return None
    if r.status_code == 401:
        raise ErrorUsuarios("AWS rechazo la firma: AUTH_SECRET distinto en los dos lados o relojes desfasados")
    r.raise_for_status()
    if not verificar(SECRETO, ts, r.headers.get("x-replica-firma"), "RESP", ruta, r.content):
        raise ErrorUsuarios("la respuesta de AWS no trae una firma valida; se ignora")
    return r.json()


def ciclo_usuarios(con, cli) -> None:
    """Sincroniza la tabla de usuarios con AWS en ambos sentidos (solo si las huellas difieren)."""
    if not SECRETO:
        return
    with con.cursor() as cur:
        cur.execute("SELECT to_regclass('public.usuarios') AS t")
        existe = cur.fetchone()["t"] is not None
        if existe:
            cur.execute(DDL_BORRADOS)
            propios, marcas = leer_todo(cur)
    con.commit()
    if not existe:                                  # el sync-api local aun no creo la tabla (primer uso)
        return
    est = _firmado(cli, "GET", "/v1/sync/usuarios/estado")
    if est is None:
        global _aviso_apagado
        if not _aviso_apagado:
            log.warning("usuarios: AWS aun no tiene la replicacion de usuarios activa (version nueva + AUTH_SECRET); "
                        "se reintenta en silencio")
            _aviso_apagado = True
        return
    _aviso_apagado = False
    if est["resumen"] == resumen(propios, marcas):
        return
    remoto = _firmado(cli, "GET", "/v1/sync/usuarios/todos")
    with con.transaction(), con.cursor() as cur:
        res = aplicar_todo(cur, remoto["usuarios"], remoto["borrados"])
        propios, marcas = leer_todo(cur)
    cambios = {k: v for k, v in res.items() if k not in ("igual", "local_gana")}
    r = _firmado(cli, "POST", "/v1/sync/usuarios/replicar", {"usuarios": propios, "borrados": marcas})
    subidos = {k: v for k, v in (r or {}).get("resultado", {}).items() if k not in ("igual", "local_gana")}
    log.info("usuarios: aqui %s | en AWS %s", cambios or "sin cambios", subidos or "sin cambios")


ESQUEMA = {
    "notas_campo": {"id", "celda_id", "texto", "autor", "version", "borrado", "creado_en", "actualizado_en", "sync_ts"},
    "sync_conflictos": {"op_id", "fila_id", "device_id", "datos_cliente", "version_servidor"},
}


def verificar_esquema():
    """Falla con un mensaje claro si la BD local no tiene las tablas/columnas que el replicador necesita."""
    with psycopg.connect(DSN, row_factory=dict_row) as con:
        for tabla, esperadas in ESQUEMA.items():
            cols = {r["column_name"] for r in con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s", (tabla,))}
            faltan = esperadas - cols
            if faltan:
                raise SystemExit(f"La tabla {tabla} no tiene las columnas {sorted(faltan)}: el replicador no puede arrancar")


def main():
    verificar_esquema()
    est = cargar()
    espera, fallos = CADA, 0
    log.info("replicador iniciado; nube=%s cada=%.0fs; usuarios=%s", NUBE, CADA, "si" if SECRETO else "no (falta AUTH_SECRET)")
    with httpx.Client(timeout=15) as cli:
        while True:
            try:
                with psycopg.connect(DSN, row_factory=dict_row) as con:
                    b = bajar(con, cli, est)
                    s = subir(con, cli, est)
                    try:
                        ciclo_usuarios(con, cli)
                    except (ErrorUsuarios, httpx.HTTPError, psycopg.Error, ValueError, KeyError) as e:
                        con.rollback()
                        log.warning("usuarios: %s: %s", type(e).__name__, e)
                guardar(est)
                if fallos:
                    log.info("conexion con la nube restablecida")
                fallos, espera = 0, CADA
            except (httpx.HTTPError, psycopg.OperationalError) as e:
                fallos += 1
                espera = min(120.0, CADA * 2 ** min(fallos, 4)) * (0.5 + random.random() / 2)
                if fallos == 1 or fallos % 10 == 0:
                    log.warning("sin conexion con la nube o la BD (%s); reintento en %.0f s", type(e).__name__, espera)
            except Exception:
                log.exception("error inesperado; reintento en %.0f s", CADA)
                espera = CADA
            time.sleep(espera)


if __name__ == "__main__":
    main()
