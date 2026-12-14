import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "pruebas" / "sre"), str(RAIZ / "herramientas")]

from dora import calcular  # noqa: E402
from sondeo_slo import incidentes, resumir  # noqa: E402

SLO = {"disponibilidad_pct": 99.5, "latencia_salud_p95_ms": 300}


def test_slo_e_incidentes():
    filas = [{"ts_ms": str(i * 5000), "endpoint": "servicio", "ok": "0" if 10 <= i < 13 else "1",
              "latencia_ms": "20"} for i in range(200)]
    r = resumir(filas, SLO)
    assert r["disponibilidad_pct"] == 98.5 and not r["cumple_slo_disponibilidad"]
    assert r["incidentes"] == 1 and r["tiempo_restauracion_medio_s"] == 15.0
    assert incidentes(filas)[0]["duracion_s"] == 15.0


def test_dora_tasa_fallo_y_recuperacion():
    filas = [
        {"ts_inicio": "2027-01-04T10:00:00-05:00", "ts_fin": "2027-01-04T10:02:00-05:00", "arquitectura": "fog", "commit": "x", "autor": "a", "resultado": "exito"},
        {"ts_inicio": "2027-01-05T10:00:00-05:00", "ts_fin": "2027-01-05T10:02:00-05:00", "arquitectura": "fog", "commit": "x", "autor": "a", "resultado": "fallo"},
        {"ts_inicio": "2027-01-05T10:30:00-05:00", "ts_fin": "2027-01-05T10:32:00-05:00", "arquitectura": "fog", "commit": "x", "autor": "a", "resultado": "exito"},
        {"ts_inicio": "2027-01-11T10:00:00-05:00", "ts_fin": "2027-01-11T10:02:00-05:00", "arquitectura": "fog", "commit": "x", "autor": "a", "resultado": "exito"},
    ]
    r = calcular(filas)
    assert r["tasa_fallo_cambios_pct"] == 25.0
    assert r["tiempo_recuperacion_mediana_min"] == 30.0
    assert r["despliegues_exitosos"] == 3
