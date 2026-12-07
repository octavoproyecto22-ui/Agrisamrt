FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir paho-mqtt==2.1.0 httpx==0.27.* \
    && useradd --create-home --uid 10001 agrismart \
    && mkdir /estado && chown agrismart:agrismart /estado
COPY ingest.py .
USER agrismart
CMD ["python", "-u", "ingest.py"]
