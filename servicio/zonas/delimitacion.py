"""Delimitación de zonas de manejo agrícola mediante k-means con restricciones de tamaño.

Este módulo es el SERVICIO CONGELADO del sistema: la misma versión se despliega sin
cambios en las arquitecturas cloud, fog e híbrida. Todo el cálculo es determinista:

* las distancias se calculan elemento a elemento (sin BLAS), para que el resultado no
  dependa de la CPU (AWS EC2 frente al servidor HP);
* la inicialización k-means++ usa un generador con semilla fija;
* los empates se resuelven con ordenamientos estables por índice;
* las etiquetas se canonizan (zona 1 = menor media de la primera variable), de modo que
  el hash del resultado permite comprobar que las tres arquitecturas producen zonas
  idénticas para los mismos datos.

Algoritmo de asignación con restricciones (heurística de arrepentimiento):
cada celda se asigna, en orden decreciente de "arrepentimiento" (distancia a su segunda
mejor zona menos distancia a la mejor), a la zona más cercana que aún tenga cupo
(tamaño máximo). Después, una fase de reparación mueve a las zonas por debajo del
tamaño mínimo las celdas cuyo traslado aumenta menos la inercia.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field

import numpy as np

VERSION_SERVICIO = "1.0.0"
DECIMALES = 9  # precisión de trabajo para que el resultado sea reproducible entre máquinas


@dataclass
class ResultadoDelimitacion:
    etiquetas: np.ndarray            # zona (1..k) de cada celda, en el orden de entrada
    centroides: np.ndarray           # k x p, en unidades originales
    tamanos: list[int]
    inercia: float                   # suma de distancias al cuadrado (espacio estandarizado)
    iteraciones: int
    silueta: float | None
    limites: tuple[int, int]         # (tamaño mínimo, tamaño máximo)
    hash_resultado: str = field(default="")


def limites_tamano(n: int, k: int, tolerancia: float) -> tuple[int, int]:
    """Tamaños mínimo y máximo admitidos por zona: n/k · (1 ± tolerancia)."""
    if not 0 <= tolerancia < 1:
        raise ValueError("La tolerancia debe estar en [0, 1).")
    ideal = n / k
    minimo = max(1, math.floor(ideal * (1 - tolerancia)))
    maximo = max(minimo, math.ceil(ideal * (1 + tolerancia)))
    if minimo * k > n or maximo * k < n:
        raise ValueError(f"Restricciones infactibles: n={n}, k={k}, min={minimo}, max={maximo}.")
    return minimo, maximo


def estandarizar(X: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    media = X.mean(axis=0)
    desv = X.std(axis=0)
    desv_segura = np.where(desv > 0, desv, 1.0)
    return (X - media) / desv_segura, media, desv_segura


def distancias(X: np.ndarray, C: np.ndarray) -> np.ndarray:
    """Distancia euclidiana al cuadrado, sin multiplicación de matrices (determinista)."""
    dif = X[:, None, :] - C[None, :, :]
    d = np.einsum("nkp,nkp->nk", dif, dif, optimize=False)
    # Redondeo: absorbe diferencias de último bit entre CPU (SIMD distinto) y evita
    # que cambien las comparaciones; los empates se resuelven después de forma estable.
    return np.round(d, DECIMALES)


def kmeans_pp(X: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    n = X.shape[0]
    centros = [X[int(rng.integers(n))]]
    d2 = distancias(X, np.array(centros))[:, 0]
    for _ in range(1, k):
        total = d2.sum()
        if total <= 0:
            idx = int(rng.integers(n))
        else:
            acumulada = np.cumsum(d2 / total)
            idx = int(np.searchsorted(acumulada, rng.random(), side="right"))
            idx = min(idx, n - 1)
        centros.append(X[idx])
        d2 = np.minimum(d2, distancias(X, X[idx][None, :])[:, 0])
    return np.array(centros)


def asignar_con_restricciones(D: np.ndarray, minimo: int, maximo: int) -> np.ndarray:
    n, k = D.shape
    preferencias = np.argsort(D, axis=1, kind="stable")
    filas = np.arange(n)
    if k > 1:
        arrepentimiento = D[filas, preferencias[:, 1]] - D[filas, preferencias[:, 0]]
    else:
        arrepentimiento = np.zeros(n)
    # Mayor arrepentimiento primero; empates por índice (lexsort usa la última clave como principal).
    orden = np.lexsort((filas, -arrepentimiento))

    etiquetas = np.full(n, -1, dtype=np.int64)
    tamanos = np.zeros(k, dtype=np.int64)
    for i in orden:
        for c in preferencias[i]:
            if tamanos[c] < maximo:
                etiquetas[i] = c
                tamanos[c] += 1
                break

    # Reparación del tamaño mínimo.
    while True:
        deficit = np.where(tamanos < minimo)[0]
        if deficit.size == 0:
            break
        c = int(deficit[0])
        donantes = tamanos[etiquetas] > minimo
        donantes &= etiquetas != c
        candidatos = np.where(donantes)[0]
        costo = D[candidatos, c] - D[candidatos, etiquetas[candidatos]]
        elegido = int(candidatos[np.lexsort((candidatos, costo))[0]])
        tamanos[etiquetas[elegido]] -= 1
        etiquetas[elegido] = c
        tamanos[c] += 1
    return etiquetas


def silueta(X: np.ndarray, etiquetas: np.ndarray) -> float | None:
    if len(np.unique(etiquetas)) < 2:
        return None
    from sklearn.metrics import silhouette_score  # importación diferida: solo para la métrica

    return float(silhouette_score(X, etiquetas, metric="euclidean"))


def hash_etiquetas(etiquetas: np.ndarray) -> str:
    h = hashlib.sha256()
    h.update(VERSION_SERVICIO.encode())
    h.update(np.asarray(etiquetas, dtype="<i4").tobytes())
    return h.hexdigest()


def delimitar(
    X: np.ndarray,
    k: int = 3,
    semilla: int = 42,
    tolerancia: float = 0.2,
    max_iter: int = 100,
    calcular_silueta: bool = True,
) -> ResultadoDelimitacion:
    X = np.asarray(X, dtype=np.float64)
    if X.ndim != 2 or X.shape[0] < 2:
        raise ValueError("Se requiere una matriz n x p con al menos dos celdas.")
    n = X.shape[0]
    if not 1 <= k <= n:
        raise ValueError("k debe estar entre 1 y el número de celdas.")
    if not np.isfinite(X).all():
        raise ValueError("Los datos contienen valores faltantes o infinitos.")

    minimo, maximo = limites_tamano(n, k, tolerancia)
    Z, media, desv = estandarizar(X)
    Z = np.round(Z, DECIMALES)
    rng = np.random.default_rng(semilla)
    C = kmeans_pp(Z, k, rng)

    etiquetas = None
    iteracion = 0
    for iteracion in range(1, max_iter + 1):
        nuevas = asignar_con_restricciones(distancias(Z, C), minimo, maximo)
        if etiquetas is not None and np.array_equal(nuevas, etiquetas):
            break
        etiquetas = nuevas
        C = np.round(np.array([Z[etiquetas == c].mean(axis=0) for c in range(k)]), DECIMALES)

    D = distancias(Z, C)
    inercia = float(D[np.arange(n), etiquetas].sum())

    # Canonización: zonas ordenadas por la media (original) de la primera variable.
    centroides_orig = C * desv + media
    orden = np.lexsort((np.arange(k), centroides_orig[:, 0]))
    mapa = np.empty(k, dtype=np.int64)
    mapa[orden] = np.arange(k)
    canon = mapa[etiquetas] + 1

    resultado = ResultadoDelimitacion(
        etiquetas=canon,
        centroides=centroides_orig[orden],
        tamanos=[int((canon == z).sum()) for z in range(1, k + 1)],
        inercia=inercia,
        iteraciones=iteracion,
        silueta=silueta(Z, canon) if calcular_silueta else None,
        limites=(minimo, maximo),
    )
    resultado.hash_resultado = hash_etiquetas(canon)
    return resultado
