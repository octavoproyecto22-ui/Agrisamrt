import csv
import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
import importlib.util  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

# Se carga con otro nombre para no chocar con servicio/app.py.
_spec = importlib.util.spec_from_file_location("banco_app", RAIZ / "infraestructura" / "banco" / "app.py")
banco = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(banco)

c = TestClient(banco.app)


def test_banco_endpoints():
    assert c.get("/salud").json()["fase"] == "infraestructura"
    r = c.get("/cpu", params={"iter": 1000}).json()
    assert r["iteraciones"] == 1000 and len(r["resultado"]) == 16
    assert c.get("/memoria", params={"mb": 5}).json()["mb"] == 5
    assert c.post("/eco", content=b"x" * 2048).json()["bytes"] == 2048
    assert "banco_peticiones_total" in c.get("/metrics").text


def test_comparar_lecturas_con_contador(tmp_path):
    env = tmp_path / "enviados.csv"
    rec = tmp_path / "recibidos.csv"
    ev = tmp_path / "eventos.csv"
    with env.open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["nodo", "seq", "ts_generacion_ms", "estado_inicial"])
        for s in range(1, 11):
            w.writerow(["n01", s, s * 1000, "publicada"])
    with rec.open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["nodo", "seq", "ts_origen_ms", "ts_recepcion_ms"])
        for s in (1, 2, 3, 6, 7, 8, 9, 10):
            w.writerow(["n01", s, s * 1000, {6: 6500, 7: 7200}.get(s, s * 1000 + 50)])
    ev.write_text("ts_ms,evento\n3000,inicio_corte\n6000,fin_corte\n")
    out = subprocess.run([sys.executable, str(RAIZ / "herramientas" / "comparar_lecturas.py"),
                          "--recibidos", str(rec), "--enviados", str(env), "--eventos", str(ev)],
                         capture_output=True, text=True, check=True).stdout
    r = json.loads(out)
    assert r["perdida_pct"] == 20.0 and r["recuperacion_s"] == 1.2 and r["corte_s"] == 3.0


def test_configuracion_infra_igual():
    r = subprocess.run([sys.executable, str(RAIZ / "herramientas" / "verificar_configuracion.py"), "--fase", "infra"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-500:]
