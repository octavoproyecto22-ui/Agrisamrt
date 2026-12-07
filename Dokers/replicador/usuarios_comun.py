"""Replicacion de usuarios entre el servidor fisico y AWS: regla de fusion y firma de los mensajes.

Lo usan los dos lados (AWS dentro del sync-api, el servidor fisico dentro del replicador), por eso solo
depende de la libreria estandar y psycopg.

Regla de fusion (la misma en los dos lados, converge sin coordinacion):
  - un usuario se identifica por id; si no hay id igual pero existe el mismo nombre de usuario, es la misma
    persona creada en los dos lados: se unifica con el id MENOR (asi los dos lados terminan con el mismo id,
    y las sesiones, que llevan el id, valen en ambos)
  - contenido: gana la edicion mas reciente (actualizado_en); en empate, un orden fijo por contenido
  - borrados: viajan como marca (usuarios_borrados); un borrado gana si es igual o mas nuevo que la ultima
    edicion del usuario; si el usuario se edito despues, el usuario sigue vivo y la marca se descarta
  - nunca se borra por replicacion al ultimo administrador activo

Firma: cada peticion y cada respuesta llevan HMAC-SHA256 con AUTH_SECRET sobre
  marca_de_tiempo . metodo . ruta . sha256(cuerpo)
y se aceptan solo dentro de una ventana de 5 minutos. Sin HTTPS esto evita que alguien en la red invente
usuarios o administradores; no oculta el contenido (los hashes bcrypt viajan visibles hasta tener HTTPS).
"""
import hashlib
import hmac
import json
import time
from collections import Counter
from datetime import datetime, timezone

CAMPOS = ("id", "usuario", "clave_hash", "rol", "activo", "creado_en", "actualizado_en")
VENTANA_S = 300

DDL_BORRADOS = """CREATE TABLE IF NOT EXISTS public.usuarios_borrados (
    id UUID PRIMARY KEY, usuario TEXT NOT NULL, borrado_en TIMESTAMPTZ NOT NULL DEFAULT now())"""


# ---------- firma ----------
def _mensaje(ts: str, metodo: str, ruta: str, cuerpo: bytes) -> bytes:
    return f"{ts}.{metodo.upper()}.{ruta}.{hashlib.sha256(cuerpo).hexdigest()}".encode()


def firmar(secreto: bytes, ts: str, metodo: str, ruta: str, cuerpo: bytes) -> str:
    return hmac.new(secreto, _mensaje(ts, metodo, ruta, cuerpo), hashlib.sha256).hexdigest()


def verificar(secreto: bytes, ts: str | None, firma: str | None, metodo: str, ruta: str, cuerpo: bytes) -> bool:
    try:
        t = int(ts or "")
    except ValueError:
        return False
    if abs(time.time() - t) > VENTANA_S:
        return False
    return hmac.compare_digest(firma or "", firmar(secreto, ts, metodo, ruta, cuerpo))


# ---------- (de)serializacion ----------
def _utc(v) -> datetime:
    if isinstance(v, str):
        v = datetime.fromisoformat(v.replace("Z", "+00:00"))
    if v.tzinfo is None:
        v = v.replace(tzinfo=timezone.utc)
    return v.astimezone(timezone.utc)


def a_json(f: dict) -> dict:
    return {"id": str(f["id"]), "usuario": f["usuario"], "clave_hash": f["clave_hash"], "rol": f["rol"],
            "activo": bool(f["activo"]), "creado_en": _utc(f["creado_en"]).isoformat(),
            "actualizado_en": _utc(f["actualizado_en"]).isoformat()}


def borrado_a_json(b: dict) -> dict:
    return {"id": str(b["id"]), "usuario": b["usuario"], "borrado_en": _utc(b["borrado_en"]).isoformat()}


def leer_todo(cur) -> tuple[list[dict], list[dict]]:
    cur.execute("SELECT * FROM usuarios ORDER BY id")
    usuarios = [a_json(f) for f in cur.fetchall()]
    cur.execute("SELECT * FROM usuarios_borrados ORDER BY id")
    return usuarios, [borrado_a_json(b) for b in cur.fetchall()]


def resumen(usuarios: list[dict], borrados: list[dict]) -> str:
    """Huella del estado: si es igual en los dos lados no hace falta intercambiar nada."""
    filas = [[u[k] for k in CAMPOS] for u in sorted(usuarios, key=lambda x: x["id"])]
    marcas = [[b["id"], b["borrado_en"]] for b in sorted(borrados, key=lambda x: x["id"])]
    return hashlib.sha256(json.dumps([filas, marcas], separators=(",", ":")).encode()).hexdigest()


# ---------- fusion ----------
def _orden(f: dict):
    return (_utc(f["actualizado_en"]), f["clave_hash"], f["rol"], bool(f["activo"]), f["usuario"])


def _remoto_gana(local: dict, remoto: dict) -> bool:
    return _orden(remoto) > _orden(local)


def _escribir(cur, id_actual, f: dict, id_nuevo: str) -> None:
    cur.execute("UPDATE usuarios SET id=%s, usuario=%s, clave_hash=%s, rol=%s, activo=%s, creado_en=%s, "
                "actualizado_en=%s WHERE id=%s",
                (id_nuevo, f["usuario"], f["clave_hash"], f["rol"], f["activo"],
                 _utc(f["creado_en"]), _utc(f["actualizado_en"]), id_actual))


def aplicar_usuario(cur, f: dict) -> str:
    cur.execute("SELECT borrado_en FROM usuarios_borrados WHERE id = %s", (f["id"],))
    marca = cur.fetchone()
    if marca:
        if _utc(marca["borrado_en"]) >= _utc(f["actualizado_en"]):
            return "borrado_gana"
        cur.execute("DELETE FROM usuarios_borrados WHERE id = %s", (f["id"],))      # se edito despues: sigue vivo
    cur.execute("SELECT * FROM usuarios WHERE id = %s", (f["id"],))
    local = cur.fetchone()
    if local is not None:                                           # mismo id
        if _remoto_gana(local, f):
            _escribir(cur, local["id"], f, f["id"])
            return "actualizado"
        return "igual" if _orden(local) == _orden(f) else "local_gana"
    cur.execute("SELECT * FROM usuarios WHERE usuario = %s", (f["usuario"],))
    local = cur.fetchone()
    if local is None:                                               # persona nueva
        cur.execute("INSERT INTO usuarios (id, usuario, clave_hash, rol, activo, creado_en, actualizado_en) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (f["id"], f["usuario"], f["clave_hash"], f["rol"], f["activo"],
                     _utc(f["creado_en"]), _utc(f["actualizado_en"])))
        return "insertado"
    # mismo nombre con otro id: la misma persona creada en los dos lados -> unificar con el id menor
    id_nuevo = min(str(local["id"]), f["id"])
    if _remoto_gana(local, f):
        _escribir(cur, local["id"], f, id_nuevo)
    elif id_nuevo != str(local["id"]):
        cur.execute("UPDATE usuarios SET id = %s WHERE id = %s", (id_nuevo, local["id"]))
    return "unificado"


def aplicar_borrado(cur, b: dict) -> str:
    cur.execute("SELECT * FROM usuarios WHERE id = %s", (b["id"],))
    local = cur.fetchone()
    if local is not None:
        if _utc(local["actualizado_en"]) > _utc(b["borrado_en"]):
            return "usuario_mas_nuevo"
        if local["rol"] == "administrador" and local["activo"]:
            cur.execute("SELECT 1 FROM usuarios WHERE rol = 'administrador' AND activo AND id <> %s LIMIT 1",
                        (b["id"],))
            if cur.fetchone() is None:
                return "omitido_ultimo_admin"
        cur.execute("DELETE FROM usuarios WHERE id = %s", (b["id"],))
    else:
        cur.execute("SELECT borrado_en FROM usuarios_borrados WHERE id = %s", (b["id"],))
        previa = cur.fetchone()
        if previa and _utc(previa["borrado_en"]) >= _utc(b["borrado_en"]):
            return "igual"                                  # marca ya conocida: nada que hacer
    cur.execute("INSERT INTO usuarios_borrados (id, usuario, borrado_en) VALUES (%s, %s, %s) "
                "ON CONFLICT (id) DO UPDATE SET borrado_en = GREATEST(usuarios_borrados.borrado_en, EXCLUDED.borrado_en)",
                (b["id"], b["usuario"], _utc(b["borrado_en"])))
    return "borrado"


def aplicar_todo(cur, usuarios: list[dict], borrados: list[dict]) -> Counter:
    """Aplica un lote. Cada fila va en su propio savepoint: una fila rota no tira el resto."""
    import psycopg
    res: Counter = Counter()
    for b in borrados:
        try:
            with cur.connection.transaction():
                res[aplicar_borrado(cur, b)] += 1
        except psycopg.Error:
            res["error"] += 1
    for f in usuarios:
        try:
            with cur.connection.transaction():
                res[aplicar_usuario(cur, f)] += 1
        except psycopg.errors.UniqueViolation:
            res["conflicto_nombre"] += 1        # otro usuario local ya tiene ese nombre: se resuelve en otro ciclo
        except psycopg.Error:
            res["error"] += 1
    return res
