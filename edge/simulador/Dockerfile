# Contenedor del gateway simulado. Necesita NET_ADMIN para aplicar los perfiles tc netem
# a SU PROPIA interfaz: así el corte o la degradación afectan solo al enlace rural
# (campo → broker) y no al resto del laboratorio.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends iproute2 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN pip install --no-cache-dir paho-mqtt==2.1.0
COPY gateway_sim.py .
ENTRYPOINT ["python", "gateway_sim.py"]
