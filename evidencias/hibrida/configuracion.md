# Verificación de configuración de las tres arquitecturas (fase: infra)

| Servicio | Parámetro | Valor (cloud) | Cloud = Fog = Híbrida |
|---|---|---|---|
| banco | image | agrismart/banco-prueba:1.0.0 | igual |
| banco | cpus | 2 | igual |
| banco | mem_limit | 3221225472 | igual |
| banco | environment | 2 elementos | igual |
| banco | ports | 1 elementos | igual |
| banco | build | 2 elementos | igual |
| cadvisor | image | gcr.io/cadvisor/cadvisor:v0.49.1 | igual |
| cadvisor | cpus | 0.25 | igual |
| cadvisor | mem_limit | 268435456 | igual |
| cadvisor | ports | 1 elementos | igual |
| cadvisor | volumes | 4 elementos | igual |
| cadvisor | privileged | True | igual |
| iperf3 | image | networkstatic/iperf3:latest | igual |
| iperf3 | cpus | 0.5 | igual |
| iperf3 | mem_limit | 268435456 | igual |
| iperf3 | ports | 1 elementos | igual |
| iperf3 | command | 1 elementos | igual |
| mosquitto | image | eclipse-mosquitto:2.0.20 | igual |
| mosquitto | cpus | 0.5 | igual |
| mosquitto | mem_limit | 268435456 | igual |
| mosquitto | environment | 2 elementos | igual |
| mosquitto | ports | 1 elementos | igual |
| mosquitto | volumes | 2 elementos | igual |
| mosquitto | entrypoint | 2 elementos | igual |
| node-exporter | image | prom/node-exporter:v1.8.2 | igual |
| node-exporter | cpus | 0.25 | igual |
| node-exporter | mem_limit | 268435456 | igual |
| node-exporter | ports | 1 elementos | igual |
| node-exporter | volumes | 1 elementos | igual |
| node-exporter | command | 1 elementos | igual |
| node-exporter | pid | host | igual |

Diferencias permitidas: etiqueta ARQUITECTURA; sincronizador fog → S3 (solo híbrida).

**Resultado: las tres arquitecturas tienen la misma configuración.**