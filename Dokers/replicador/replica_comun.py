"""Regla de replicacion de notas_campo entre el servidor fisico y AWS (la misma en los dos lados).

- fila nueva            -> se inserta
- version mayor         -> reemplaza
- version menor o igual y mismo contenido -> no hace nada (idempotente, evita bucles)
- misma version, contenido distinto (se escribio en los dos lados) -> gana el mas reciente
  (actualizado_en, borrado, texto: determinista). El ganador se guarda con version+1 para que
  los telefonos y el otro servidor lo adopten, y el perdedor queda en sync_conflictos.
"""
import json
import uuid
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

CAMPOS = ("id", "celda_id", "texto", "autor", "version", "borrado", "creado_en", "actualizado_en")


def _ts(v) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def fila_a_json(f: dict) -> dict:
    """Fila de la BD -> dict apto para JSON (sin sync_ts: cada servidor sella el suyo)."""
    out = {k: f[k] for k in CAMPOS}
    out["id"] = str(out["id"])
    out["creado_en"] = _ts(out["creado_en"]).isoformat()
    out["actualizado_en"] = _ts(out["actualizado_en"]).isoformat()
    return out


def _clave(celda_id, texto, borrado, actualizado_en):
    return (_ts(actualizado_en), bool(borrado), texto or "", celda_id or "")


def aplicar_fila(cur, r: dict, origen: str) -> str:
    """Aplica una fila recibida. Devuelve: insertada | actualizada | igual | conflicto_gana_remoto |
    conflicto_gana_local | omitida (la celda no existe aqui)."""
    cur.execute("SELECT celda_id, texto, autor, version, borrado, actualizado_en FROM notas_campo "
                "WHERE id = %s FOR UPDATE", (r["id"],))
    f = cur.fetchone()
    if f is None:
        try:
            with cur.connection.transaction():          # savepoint: una celda ausente no aborta el lote
                cur.execute("INSERT INTO notas_campo (id, celda_id, texto, autor, version, borrado, creado_en, actualizado_en) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                            (r["id"], r["celda_id"], r["texto"], r["autor"], r["version"], r["borrado"],
                             r["creado_en"], r["actualizado_en"]))
        except psycopg.errors.ForeignKeyViolation:
            return "omitida"
        return "insertada"

    if r["version"] > f["version"]:
        _actualizar(cur, r["id"], r["celda_id"], r["texto"], r["version"], r["borrado"], r["actualizado_en"])
        return "actualizada"
    if r["version"] < f["version"]:
        return "igual"                                  # lo local es mas nuevo: viajara en el otro sentido

    if (f["celda_id"], f["texto"], f["borrado"]) == (r["celda_id"], r["texto"], r["borrado"]):
        return "igual"

    # misma version, distinto contenido: conflicto
    k_local = _clave(f["celda_id"], f["texto"], f["borrado"], f["actualizado_en"])
    k_remoto = _clave(r["celda_id"], r["texto"], r["borrado"], r["actualizado_en"])
    nueva = f["version"] + 1
    if k_remoto > k_local:
        perdedor = {"celda_id": f["celda_id"], "texto": f["texto"], "borrado": f["borrado"], "origen": "local"}
        _actualizar(cur, r["id"], r["celda_id"], r["texto"], nueva, r["borrado"], r["actualizado_en"])
        resultado = "conflicto_gana_remoto"
    else:
        perdedor = {"celda_id": r["celda_id"], "texto": r["texto"], "borrado": r["borrado"], "origen": origen}
        _actualizar(cur, r["id"], f["celda_id"], f["texto"], nueva, f["borrado"], f["actualizado_en"])
        resultado = "conflicto_gana_local"
    cur.execute("INSERT INTO sync_conflictos (op_id, fila_id, device_id, datos_cliente, version_servidor) "
                "VALUES (%s, %s, %s, %s, %s)", (uuid.uuid4(), r["id"], "replica:" + origen, Jsonb(perdedor), nueva))
    return resultado


def _actualizar(cur, id_, celda_id, texto, version, borrado, actualizado_en):
    cur.execute("UPDATE notas_campo SET celda_id = %s, texto = %s, version = %s, borrado = %s, "
                "actualizado_en = %s WHERE id = %s", (celda_id, texto, version, borrado, actualizado_en, id_))
