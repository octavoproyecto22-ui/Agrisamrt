import json
import sys
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "servicio"), str(RAIZ / "herramientas")]

from app import app  # noqa: E402
from generar_celdas import generar  # noqa: E402
from zonas.delimitacion import delimitar, limites_tamano  # noqa: E402

cliente = TestClient(app)


@pytest.mark.parametrize("n", [300, 1000, 2500])
def test_restricciones_de_tamano(n):
    s = generar(n)
    X = np.array([[c["valores"][v] for v in s["variables"]] for c in s["celdas"]])
    r = delimitar(X, k=3, tolerancia=0.2)
    minimo, maximo = limites_tamano(n, 3, 0.2)
    assert sum(r.tamanos) == n
    assert all(minimo <= t <= maximo for t in r.tamanos)
    assert -1 <= r.silueta <= 1


def test_determinismo_y_hash():
    s = generar(1000)
    X = np.array([[c["valores"][v] for v in s["variables"]] for c in s["celdas"]])
    a, b = delimitar(X, semilla=42), delimitar(X, semilla=42)
    assert a.hash_resultado == b.hash_resultado
    assert np.array_equal(a.etiquetas, b.etiquetas)


def test_ruido_de_ultimo_bit_no_cambia_resultado():
    """Simula diferencias de redondeo entre CPU (EC2 vs servidor HP)."""
    s = generar(1000)
    X = np.array([[c["valores"][v] for v in s["variables"]] for c in s["celdas"]])
    ruido = X * (1 + np.random.default_rng(0).uniform(-1e-15, 1e-15, X.shape))
    assert delimitar(X).hash_resultado == delimitar(ruido).hash_resultado


def test_etiquetas_canonicas_ordenadas_por_primera_variable():
    s = generar(300)
    X = np.array([[c["valores"][v] for v in s["variables"]] for c in s["celdas"]])
    r = delimitar(X)
    assert list(r.centroides[:, 0]) == sorted(r.centroides[:, 0])


def test_tolerancia_fuera_de_rango():
    with pytest.raises(ValueError):
        limites_tamano(5, 3, 1.5)


def test_api_trabajo_completo():
    cuerpo = generar(300)
    r = cliente.post("/trabajos", json=cuerpo)
    assert r.status_code == 200
    d = r.json()
    assert d["n_celdas"] == 300 and len(d["zonas"]) == 300
    assert d["version_servicio"] == "1.0.0"
    assert len(d["hash_resultado"]) == 64


def test_api_variable_faltante():
    cuerpo = generar(300)
    del cuerpo["celdas"][3]["valores"]["ph"]
    assert cliente.post("/trabajos", json=cuerpo).status_code == 422


def test_api_salud_y_metricas():
    assert cliente.get("/salud").json()["estado"] == "ok"
    assert "zonas_trabajos_total" in cliente.get("/metrics").text
