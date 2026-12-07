"""Usuarios, roles y sesiones de AgriSmart (se monta en main.py con include_router).

Rutas (bajo /v1/sync/ para pasar por el proxy actual sin tocar el Caddyfile):
  POST   /v1/sync/auth/registro        autoregistro: solo usuario + clave -> rol 'agricultor', activo al instante
  POST   /v1/sync/auth/login
  GET    /v1/sync/auth/yo              quien soy (valida el token y devuelve el rol actual)
  GET    /v1/sync/admin/usuarios       \
  POST   /v1/sync/admin/usuarios        |  solo rol 'administrador'
  PATCH  /v1/sync/admin/usuarios/{id}   |
  DELETE /v1/sync/admin/usuarios/{id}  /

Seguridad: bcrypt para las claves, usuario unico (sin distinguir mayusculas), clave minima de 4
caracteres, token firmado con HMAC, el rol se lee de la BD en cada peticion (un cambio de rol aplica ya).

Secreto de firma: si existe la variable AUTH_SECRET se usa ese (debe ser IGUAL en el servidor fisico y en
AWS: asi una sesion emitida en uno vale en el otro y se puede replicar la tabla de usuarios). Sin ella se
usa un secreto propio guardado en la BD (cada servidor firma distinto: las sesiones no cruzan).
Los borrados dejan una marca en usuarios_borrados para que la replicacion no los resucite.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid
from typing import Literal

import bcrypt
import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from psycopg.rows import dict_row
from pydantic import BaseModel, field_validator

DSN = os.environ["DATABASE_URL"]
# SOLO DEV/DEMO: clave inicial del administrador. En un despliegue real define ADMIN_INICIAL_CLAVE
# con otra clave (o cambiala desde el panel) antes de exponer el servidor.
ADMIN_USUARIO = os.environ.get("ADMIN_INICIAL_USUARIO", "admin")
ADMIN_CLAVE = os.environ["ADMIN_INICIAL_CLAVE"]
TOKEN_DIAS = int(os.environ.get("TOKEN_DIAS", "30"))
AUTH_SECRET = os.environ.get("AUTH_SECRET", "").strip()
_NS_ADMIN = uuid.UUID("6f1c2d0e-8a4b-4c57-9b1e-3d2a7c5e9f10")   # id fijo del admin sembrado: igual en cada servidor
CLAVE_MIN = 4
ROLES = ("administrador", "agricultor")

router = APIRouter()
_listo = False
_secreto: bytes | None = None
_fallos: dict[str, tuple[int, float]] = {}      # usuario -> (intentos seguidos, bloqueado hasta)
_HASH_FALSO = bcrypt.hashpw(b"x", bcrypt.gensalt(rounds=10)).decode()   # iguala tiempos si el usuario no existe


def conectar():
    return psycopg.connect(DSN, row_factory=dict_row)


def _asegurar() -> None:
    """Crea tablas, el secreto de firma y el primer administrador (una vez por proceso)."""
    global _listo, _secreto
    if _listo:
        return
    with conectar() as con, con.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS public.usuarios (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            usuario TEXT NOT NULL UNIQUE,
            clave_hash TEXT NOT NULL,
            rol TEXT NOT NULL DEFAULT 'agricultor' CHECK (rol IN ('administrador', 'agricultor')),
            activo BOOLEAN NOT NULL DEFAULT true,
            creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
            actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now())""")
        cur.execute("""CREATE TABLE IF NOT EXISTS public.usuarios_borrados (
            id UUID PRIMARY KEY, usuario TEXT NOT NULL, borrado_en TIMESTAMPTZ NOT NULL DEFAULT now())""")
        cur.execute("CREATE TABLE IF NOT EXISTS public.auth_config (clave TEXT PRIMARY KEY, valor TEXT NOT NULL)")
        cur.execute("INSERT INTO auth_config (clave, valor) VALUES ('secreto', %s) ON CONFLICT DO NOTHING",
                    (secrets.token_hex(32),))
        cur.execute("SELECT valor FROM auth_config WHERE clave = 'secreto'")
        _secreto = (AUTH_SECRET or cur.fetchone()["valor"]).encode()
        cur.execute("SELECT 1 FROM usuarios WHERE rol = 'administrador' LIMIT 1")
        if cur.fetchone() is None:
            cur.execute("INSERT INTO usuarios (id, usuario, clave_hash, rol) VALUES (%s, %s, %s, 'administrador') "
                        "ON CONFLICT (usuario) DO UPDATE SET rol = 'administrador', activo = true",
                        (uuid.uuid5(_NS_ADMIN, ADMIN_USUARIO), ADMIN_USUARIO, _hash(ADMIN_CLAVE)))
    _listo = True


def secreto_replica() -> bytes | None:
    """Secreto compartido para firmar la replicacion de usuarios. None = no configurado (replicacion apagada)."""
    return AUTH_SECRET.encode() if AUTH_SECRET else None


def _hash(clave: str) -> str:
    return bcrypt.hashpw(clave.encode(), bcrypt.gensalt()).decode()


# ---------- validacion ----------
def _usuario_ok(v: str) -> str:
    v = v.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,32}", v):
        raise ValueError("El usuario debe tener de 3 a 32 caracteres: letras, numeros, punto, guion o guion bajo")
    return v


def _clave_ok(v: str) -> str:
    if len(v) < CLAVE_MIN:
        raise ValueError(f"La contrasena debe tener al menos {CLAVE_MIN} caracteres")
    if len(v.encode()) > 72:                       # limite de bcrypt
        raise ValueError("La contrasena es demasiado larga (maximo 72 bytes)")
    return v


class Credenciales(BaseModel):
    usuario: str
    clave: str

    @field_validator("usuario")
    @classmethod
    def _u(cls, v): return _usuario_ok(v)

    @field_validator("clave")
    @classmethod
    def _c(cls, v): return _clave_ok(v)


class Acceso(BaseModel):                           # el login no re-valida reglas: solo compara
    usuario: str
    clave: str


class NuevoUsuario(Credenciales):
    rol: Literal["administrador", "agricultor"] = "agricultor"


class CambioUsuario(BaseModel):
    usuario: str | None = None
    clave: str | None = None
    rol: Literal["administrador", "agricultor"] | None = None
    activo: bool | None = None

    @field_validator("usuario")
    @classmethod
    def _u(cls, v): return None if v is None else _usuario_ok(v)

    @field_validator("clave")
    @classmethod
    def _c(cls, v): return None if v is None else _clave_ok(v)


# ---------- tokens ----------
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _firmar(datos: dict) -> str:
    cuerpo = _b64(json.dumps(datos, separators=(",", ":")).encode())
    return cuerpo + "." + _b64(hmac.new(_secreto, cuerpo.encode(), hashlib.sha256).digest())


def _leer(token: str) -> dict:
    try:
        cuerpo, firma = token.split(".")
        esperada = _b64(hmac.new(_secreto, cuerpo.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(firma, esperada):
            raise ValueError
        datos = json.loads(base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4)))
        if datos["exp"] < time.time():
            raise ValueError
        return datos
    except Exception:
        raise HTTPException(401, "Sesion invalida o vencida") from None


def _publico(f: dict) -> dict:
    return {"id": f["id"], "usuario": f["usuario"], "rol": f["rol"], "activo": f["activo"],
            "creado_en": f.get("creado_en")}


def _sesion(f: dict) -> dict:
    token = _firmar({"uid": str(f["id"]), "exp": int(time.time()) + TOKEN_DIAS * 86400})
    return jsonable_encoder({"token": token, "usuario": _publico(f)})


def usuario_actual(authorization: str | None = Header(default=None)) -> dict:
    _asegurar()
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Falta iniciar sesion")
    datos = _leer(authorization[7:].strip())
    with conectar() as con, con.cursor() as cur:
        cur.execute("SELECT * FROM usuarios WHERE id = %s", (datos["uid"],))
        f = cur.fetchone()
    if f is None or not f["activo"]:
        raise HTTPException(401, "La cuenta ya no existe o esta desactivada")
    return f


def solo_admin(u: dict = Depends(usuario_actual)) -> dict:
    if u["rol"] != "administrador":
        raise HTTPException(403, "Solo el administrador puede hacer esto")
    return u


# ---------- autenticacion ----------
@router.post("/v1/sync/auth/registro", status_code=201)
def registro(c: Credenciales):
    """Autoregistro: siempre rol agricultor (el rol nunca viene del cliente) y activo al instante."""
    _asegurar()
    try:
        with conectar() as con, con.cursor() as cur:
            cur.execute("INSERT INTO usuarios (usuario, clave_hash, rol) VALUES (%s, %s, 'agricultor') RETURNING *",
                        (c.usuario, _hash(c.clave)))
            f = cur.fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "Ese usuario ya existe") from None
    return _sesion(f)


@router.post("/v1/sync/auth/login")
def login(a: Acceso):
    _asegurar()
    usuario = a.usuario.strip().lower()
    intentos, hasta = _fallos.get(usuario, (0, 0.0))
    if hasta > time.time():
        raise HTTPException(429, "Demasiados intentos. Espera un minuto.", headers={"Retry-After": "60"})
    with conectar() as con, con.cursor() as cur:
        cur.execute("SELECT * FROM usuarios WHERE usuario = %s", (usuario,))
        f = cur.fetchone()
    ok = bcrypt.checkpw(a.clave.encode()[:72], (f["clave_hash"] if f else _HASH_FALSO).encode())
    if not (f and ok and f["activo"]):
        intentos += 1
        _fallos[usuario] = (0, time.time() + 60) if intentos >= 5 else (intentos, 0.0)
        raise HTTPException(401, "Usuario o contrasena incorrectos")
    _fallos.pop(usuario, None)
    return _sesion(f)


@router.get("/v1/sync/auth/yo")
def yo(u: dict = Depends(usuario_actual)):
    return jsonable_encoder({"usuario": _publico(u)})


# ---------- administracion de usuarios ----------
def _otro_admin_activo(cur, excepto) -> bool:
    cur.execute("SELECT 1 FROM usuarios WHERE rol = 'administrador' AND activo AND id <> %s LIMIT 1", (excepto,))
    return cur.fetchone() is not None


@router.get("/v1/sync/admin/usuarios")
def listar(_: dict = Depends(solo_admin)):
    with conectar() as con, con.cursor() as cur:
        cur.execute("SELECT * FROM usuarios ORDER BY creado_en")
        return jsonable_encoder({"usuarios": [_publico(f) for f in cur.fetchall()]})


@router.post("/v1/sync/admin/usuarios", status_code=201)
def crear(n: NuevoUsuario, _: dict = Depends(solo_admin)):
    try:
        with conectar() as con, con.cursor() as cur:
            cur.execute("INSERT INTO usuarios (usuario, clave_hash, rol) VALUES (%s, %s, %s) RETURNING *",
                        (n.usuario, _hash(n.clave), n.rol))
            return jsonable_encoder({"usuario": _publico(cur.fetchone())})
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "Ese usuario ya existe") from None


@router.patch("/v1/sync/admin/usuarios/{uid}")
def editar(uid: uuid.UUID, c: CambioUsuario, yo_: dict = Depends(solo_admin)):
    with conectar() as con, con.cursor() as cur:
        cur.execute("SELECT * FROM usuarios WHERE id = %s FOR UPDATE", (uid,))
        f = cur.fetchone()
        if f is None:
            raise HTTPException(404, "Usuario no encontrado")
        quita_admin = f["rol"] == "administrador" and f["activo"] and (
            c.rol == "agricultor" or c.activo is False)
        if quita_admin and not _otro_admin_activo(cur, uid):
            raise HTTPException(409, "Debe quedar al menos un administrador activo")
        campos, vals = [], []
        if c.usuario is not None: campos.append("usuario = %s"); vals.append(c.usuario)
        if c.clave is not None: campos.append("clave_hash = %s"); vals.append(_hash(c.clave))
        if c.rol is not None: campos.append("rol = %s"); vals.append(c.rol)
        if c.activo is not None: campos.append("activo = %s"); vals.append(c.activo)
        if not campos:
            raise HTTPException(422, "No hay nada que cambiar")
        try:
            cur.execute(f"UPDATE usuarios SET {', '.join(campos)}, actualizado_en = now() WHERE id = %s RETURNING *",
                        (*vals, uid))
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "Ese usuario ya existe") from None
        return jsonable_encoder({"usuario": _publico(cur.fetchone())})


@router.delete("/v1/sync/admin/usuarios/{uid}")
def borrar(uid: uuid.UUID, yo_: dict = Depends(solo_admin)):
    with conectar() as con, con.cursor() as cur:
        cur.execute("SELECT * FROM usuarios WHERE id = %s FOR UPDATE", (uid,))
        f = cur.fetchone()
        if f is None:
            raise HTTPException(404, "Usuario no encontrado")
        if f["rol"] == "administrador" and f["activo"] and not _otro_admin_activo(cur, uid):
            raise HTTPException(409, "No puedes borrar al unico administrador activo")
        cur.execute("DELETE FROM usuarios WHERE id = %s", (uid,))
        cur.execute("INSERT INTO usuarios_borrados (id, usuario) VALUES (%s, %s) "
                    "ON CONFLICT (id) DO UPDATE SET borrado_en = now()", (uid, f["usuario"]))
    return {"ok": True}
