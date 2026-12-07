# Imagen única del servicio de zonas: se usa igual en nube, fog e híbrida.
FROM python:3.12-slim

# CBC (solver del MILP) viene incluido en PuLP; no hace falta instalarlo aparte.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

# Usuario sin privilegios (buena práctica de seguridad vista en DAE 06).
RUN useradd --create-home --uid 10001 agrismart
USER agrismart

EXPOSE 8000
# WORKERS se ajusta por arquitectura (número de núcleos disponibles).
ENV WORKERS=2
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WORKERS}"]
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health').status==200 else 1)"
