# Una sola imagen para la ingesta (comando por defecto) y el sincronizador de la híbrida.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY agrismart_ingesta ./agrismart_ingesta
VOLUME ["/datos"]
EXPOSE 8001 8002
# Un solo proceso: el cliente MQTT y el contador de métricas deben ser únicos.
CMD ["uvicorn", "agrismart_ingesta.servidor:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
