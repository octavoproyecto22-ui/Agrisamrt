"""Prueba funcional de una replica NUEVA. Crea y borra una cuenta y una nota de prueba."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request
import uuid


def request(base, path, data=None, token=None, method=None, expected=200):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(base + path, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            status, result = response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        status, result = exc.code, json.load(exc)
    if status != expected:
        raise RuntimeError(f"{path}: HTTP {status}, se esperaba {expected}")
    return result


def esperar(check, description):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(1)
    raise RuntimeError("No se verifico: " + description)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cloud", default="http://127.0.0.1:8080")
    parser.add_argument("--fog", help="Por ejemplo http://127.0.0.1:8081")
    parser.add_argument("--iot", action="store_true", help="Publica un evento de prueba en el broker local")
    parser.add_argument("--failover", action="store_true", help="Pausa el proxy Fog y su latido durante unos 50 segundos")
    args = parser.parse_args()
    if (args.iot or args.failover) and not args.fog:
        parser.error("--iot y --failover requieren --fog")
    root = Path(__file__).resolve().parent
    values = dict(line.split("=", 1) for line in (root / ".env").read_text().splitlines()
                  if line and not line.startswith("#") and "=" in line)
    creds = {"usuario": values["ADMIN_INICIAL_USUARIO"], "clave": values["ADMIN_INICIAL_CLAVE"]}
    for base in (args.cloud, args.fog):
        if not base:
            continue
        health = request(base, "/health")
        assert health["base_datos"] is True
        celdas = request(base, "/v1/sync/celdas")["celdas"]
        assert len(celdas) > 0
        request(base, "/v1/sync/lecturas")
        request(base, "/v1/sync/auth/login", creds)
        print(f"OK {health['arquitectura']}: BD, {len(celdas)} celdas, lecturas y login", flush=True)

    admin = request(args.cloud, "/v1/sync/auth/login", creds)["token"]
    user = {"usuario": "replica_" + uuid.uuid4().hex[:12], "clave": uuid.uuid4().hex}
    session = request(args.cloud, "/v1/sync/auth/registro", user, expected=201)
    uid = session["usuario"]["id"]
    request(args.cloud, "/v1/sync/auth/yo", token=session["token"])

    if args.fog:
        esperar(lambda: any(u["id"] == uid for u in request(
            args.fog, "/v1/sync/admin/usuarios", token=admin)["usuarios"]), "usuario Cloud -> Fog")
        request(args.fog, "/v1/sync/auth/yo", token=session["token"])
        print("OK usuarios Cloud -> Fog y sesion compartida", flush=True)
        # Verificar tambien que un usuario creado en Fog llegue a Cloud.
        reverse_user = {"usuario": "replica_" + uuid.uuid4().hex[:12], "clave": uuid.uuid4().hex}
        reverse = request(args.fog, "/v1/sync/auth/registro", reverse_user, expected=201)
        reverse_uid = reverse["usuario"]["id"]
        esperar(lambda: any(u["id"] == reverse_uid for u in request(
            args.cloud, "/v1/sync/admin/usuarios", token=admin)["usuarios"]), "usuario Fog -> Cloud")
        request(args.cloud, "/v1/sync/admin/usuarios/" + reverse_uid, token=admin, method="DELETE")

        note_id, op_id = str(uuid.uuid4()), str(uuid.uuid4())
        change = {"op_id": op_id, "tabla": "notas_campo", "id": note_id, "op": "upsert",
                  "base_version": 0, "datos": {"texto": "prueba-replica", "celda_id": celdas[0]["id"]}}

        def push(change):
            return request(args.fog, "/v1/sync/push", {"device_id": "verificacion-replica", "cambios": [change]})["resultados"][0]

        def nota_nube(version, deleted=False):
            rows = request(args.cloud, "/v1/sync/pull")["cambios"]
            return any(n["id"] == note_id and n["version"] == version and n["borrado"] == deleted for n in rows)

        assert push(change)["estado"] == "aplicado"
        assert push(change)["estado"] == "duplicado"
        esperar(lambda: nota_nube(1), "nota Fog -> Cloud")
        change.update(op_id=str(uuid.uuid4()), base_version=1, datos={"texto": "prueba-editada", "celda_id": celdas[0]["id"]})
        assert push(change)["version"] == 2
        esperar(lambda: nota_nube(2), "edicion y trigger sync_ts")
        change.update(op_id=str(uuid.uuid4()), base_version=0)
        assert push(change)["estado"] == "conflicto"
        change.update(op_id=str(uuid.uuid4()), base_version=2, op="delete")
        assert push(change)["version"] == 3
        esperar(lambda: nota_nube(3, True), "borrado de nota")
        print("OK notas: alta, reintento idempotente, edicion, conflicto y borrado replicados", flush=True)

    request(args.cloud, "/v1/sync/admin/usuarios/" + uid, token=admin, method="DELETE")
    if args.fog:
        esperar(lambda: all(u["id"] not in (uid, reverse_uid) for u in request(
            args.fog, "/v1/sync/admin/usuarios", token=admin)["usuarios"]), "borrado de usuarios")
        print("OK borrados de usuarios replicados", flush=True)

    if args.iot:
        now = datetime.now(timezone.utc)
        node = "0000000000000001"
        sequence = int(now.timestamp() * 1000)
        event = {"time": now.isoformat(), "deviceInfo": {"devEui": node},
                 "rxInfo": [{"rssi": -50}], "object": {"humedad_suelo": 31.5, "bateria_v": 3.7}}
        command = ["docker", "compose", "--env-file", str(root / ".env"), "-f", str(root / "compose.yaml"),
                   "--profile", "iot", "--profile", "fog", "run", "--rm", "--no-deps", "-T", "--entrypoint", "sh",
                   "mqtt-init", "-c", 'mosquitto_pub -h mosquitto -u chirpstack -P "$MQTT_PASS_CHIRPSTACK" -q 1 -t application/prueba/device/prueba/event/up -l']
        for _ in range(2):
            subprocess.run(command, input=json.dumps(event) + "\n", text=True, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        esperar(lambda: any(l["nodo_id"] == node and l["secuencia"] == sequence
                            for l in request(args.fog, "/v1/sync/lecturas?nodo_id=" + node)["lecturas"]),
                "evento MQTT -> adaptador -> ingesta -> PostgreSQL")
        readings = request(args.fog, "/v1/sync/lecturas?nodo_id=" + node)["lecturas"]
        assert sum(l["secuencia"] == sequence for l in readings) == 1
        print("OK evento MQTT -> adaptador -> ingesta -> PostgreSQL (reenvio idempotente)", flush=True)

    if args.failover:
        compose = ["docker", "compose", "--env-file", str(root / ".env"), "-f", str(root / "compose.yaml"),
                   "--profile", "fog", "--profile", "iot"]
        def control(action):
            subprocess.run(compose + [action, "latido", "fog-proxy"], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        def esperar_modo(mode):
            deadline = time.monotonic() + 65
            while time.monotonic() < deadline:
                if request(args.cloud, "/v1/sync/modo")["efectivo"] == mode:
                    return
                time.sleep(1)
            raise RuntimeError("Cloud no paso a " + mode)
        failover_note = str(uuid.uuid4())
        print("Probando caida de Fog y toma automatica de Cloud (umbral de 45 s)...", flush=True)
        try:
            control("stop")
            esperar_modo("activo")
            change = {"op_id": str(uuid.uuid4()), "tabla": "notas_campo", "id": failover_note,
                      "op": "upsert", "base_version": 0, "datos": {"texto": "prueba-failover"}}
            result = request(args.cloud, "/v1/sync/push", {"device_id": "verificacion", "cambios": [change]})
            assert result["resultados"][0]["estado"] == "aplicado"
        finally:
            control("start")
        esperar_modo("standby")
        esperar(lambda: any(n["id"] == failover_note for n in request(args.fog, "/v1/sync/pull")["cambios"]),
                "nota escrita en Cloud durante la caida replicada hacia Fog")
        change.update(op_id=str(uuid.uuid4()), base_version=1, op="delete")
        request(args.fog, "/v1/sync/push", {"device_id": "verificacion", "cambios": [change]})
        esperar(lambda: any(n["id"] == failover_note and n["borrado"] for n in
                            request(args.cloud, "/v1/sync/pull")["cambios"]), "limpieza de prueba failover")
        print("OK Cloud activo al caer Fog, regreso a standby y nota Cloud -> Fog recuperada", flush=True)
    print("Verificacion funcional completada.", flush=True)


if __name__ == "__main__":
    main()
