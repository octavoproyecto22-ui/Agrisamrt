FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "psycopg[binary]==3.2.*" "httpx==0.27.*"
COPY replicador.py replica_comun.py usuarios_comun.py ./
CMD ["python", "replicador.py"]
