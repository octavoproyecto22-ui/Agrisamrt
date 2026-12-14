# Imagen única del servicio congelado. Se construye UNA vez, se etiqueta con la versión
# (agrismart/servicio-zonas:1.0.0) y se despliega igual en cloud, fog e híbrida.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    PROMETHEUS_MULTIPROC_DIR=/tmp/prom
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir -p /tmp/prom
COPY zonas ./zonas
COPY app.py .

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/salud')"
# Número de procesos = WORKERS (comun.env), igual en las tres arquitecturas.
CMD ["sh", "-c", "exec uvicorn app:app --host 0.0.0.0 --port 8000 --workers ${WORKERS:-2}"]
