FROM python:3.12-slim
RUN pip install --no-cache-dir paho-mqtt==2.1.0
COPY adapter.py /app/adapter.py
USER nobody
CMD ["python", "-u", "/app/adapter.py"]
