import csv
import gzip
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "ingesta"), str(RAIZ / "edge" / "simulador")]

from agrismart_ingesta.almacen import Almacen  # noqa: E402
from agrismart_ingesta.sincronizador import ciclo  # noqa: E402
from gateway_sim import ColaPersistente  # noqa: E402


def lectura(seq, nodo="n01", ts=1000):
    return {"corrida": "c1", "nodo": nodo, "seq": seq, "ts": ts + seq, "valores": {"humedad": 30}}


def test_deduplicacion_por_corrida_nodo_seq(tmp_path):
    a = Almacen(tmp_path / "l.db")
    assert a.insertar(lectura(1)) is True
    assert a.insertar(lectura(1)) is False          # reenvío del buffer edge
    assert a.insertar(lectura(1, nodo="n02")) is True
    assert a.resumen_corrida("c1")["recibidas"] == 2


class S3Falso:
    def __init__(self, falla=False):
        self.objetos, self.falla = {}, falla

    def put_object(self, Bucket, Key, Body, **_):
        if self.falla:
            raise ConnectionError("sin red")
        self.objetos[Key] = Body


def test_outbox_no_marca_si_la_nube_falla(tmp_path):
    a = Almacen(tmp_path / "l.db")
    for i in range(1, 11):
        a.insertar(lectura(i))
    try:
        ciclo(a, S3Falso(falla=True), "b", "p/", 500)
    except ConnectionError:
        pass
    assert a.contar_pendientes() == 10               # nada se pierde
    s3 = S3Falso()
    assert ciclo(a, s3, "b", "p/", 4) == 4
    assert a.contar_pendientes() == 6
    lineas = gzip.decompress(next(iter(s3.objetos.values()))).decode().strip().split("\n")
    assert [json.loads(x)["seq"] for x in lineas] == [1, 2, 3, 4]


def test_cola_persistente_fifo_y_supervivencia(tmp_path):
    ruta = str(tmp_path / "cola.db")
    c = ColaPersistente(ruta)
    for i in range(5):
        c.encolar("t", f"m{i}".encode())
    primeros = c.siguientes(0, 2)
    c.borrar(primeros[0][0])
    c2 = ColaPersistente(ruta)                       # "reinicio" del gateway
    assert [x[2] for x in c2.siguientes(0, 10)] == [b"m1", b"m2", b"m3", b"m4"]
