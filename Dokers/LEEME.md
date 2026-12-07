# Réplica de AgriSmart desde cero

Esta carpeta permite levantar una instalación nueva en Docker y desplegarla en
Amazon Linux 2023 desde AWS CloudShell. Se conservaron los comprimidos originales
como referencia; para ejecutar se usan las fuentes de esta carpeta.

La réplica completa ejecuta **Cloud, Fog e IoT en una sola máquina**, con dos bases
PostGIS separadas. Sirve para reproducir y probar el funcionamiento del proyecto.
El montaje original del LEEME usaba un servidor físico y EC2 conectado a RDS:
esta réplica utiliza PostgreSQL en Docker y no requiere crear RDS. Los sensores,
el gateway de radio y los dispositivos de ChirpStack se configuran por separado.

## Estructura y cambios respecto a los respaldos

| Ruta | Contenido |
|---|---|
| `compose.yaml` | Cloud por defecto; perfiles `fog` e `iot` para la réplica completa |
| `service/` | API FastAPI de zonas y lecturas, compartida por Cloud y Fog |
| `sync-cloud/`, `sync-fog/` | Notas, autenticación y administración de usuarios |
| `replicador/`, `latido.sh` | Réplica de notas/usuarios y cambio automático de Cloud a activo |
| `db/` | Esquema SQL reconstruido y las 531 celdas incluidas en el respaldo |
| `iot/`, `adapter/`, `ingest/` | MQTT, Redis, ChirpStack, gateway bridge e ingesta persistente |
| `preparar.py` | Genera `.env` con claves nuevas sin sobrescribirlo después |
| `verificar.py` | Pruebas funcionales de las APIs, réplica y MQTT |
| `aws/` | Infraestructura y comandos para CloudShell y Amazon Linux |

Los respaldos apuntaban a rutas `/opt/agrismart/repo/db` y `repo/ingest` que no
estaban incluidas. Se añadió el esquema necesario para las consultas de las APIs,
el trigger `sync_ts` de las notas y un receptor MQTT con cola SQLite persistente.
El código de cálculo de zonas se restauró del respaldo junto con sus siete pruebas.
Se eliminaron las direcciones del servidor anterior y las claves predeterminadas
del código restaurado. Los `.env` de respaldo, contraseñas del broker, cursores de
réplica y bases SQLite anteriores no se importan a la instalación nueva.

```mermaid
flowchart LR
    App[App Expo] --> Fog[Fog :8081]
    App --> Cloud[Cloud :8080]
    Fog --> FDB[(PostGIS Fog)]
    Cloud --> CDB[(PostGIS Cloud)]
    FDB <-->|notas y usuarios| Replica[Replicador]
    Replica <--> Cloud
    Latido[Latido de Fog] --> Cloud
    Radio[Gateway LoRa externo] --> Bridge[Gateway bridge]
    Bridge <--> MQTT[MQTT]
    MQTT <--> ChirpStack[ChirpStack y Redis]
    MQTT --> Adaptador[Adaptador]
    Adaptador --> MQTT
    MQTT --> Ingesta[Ingesta y cola persistente]
    Ingesta --> Fog
```

## 1. Levantar en el equipo local

Requisitos: Docker con motor Linux y Docker Compose, y Python 3.9 o superior.
En Windows debe estar iniciado Docker Desktop. Desde la raíz del repositorio:

```powershell
python Dokers/preparar.py
docker compose --env-file Dokers/.env -f Dokers/compose.yaml --profile fog --profile iot up -d --build --wait --wait-timeout 600
python Dokers/verificar.py --fog http://127.0.0.1:8081 --iot
```

En Linux los mismos comandos funcionan usando `python3` y, si tu usuario no
pertenece al grupo Docker, `sudo docker`. Para ejecutar `verificar.py --iot`,
ese usuario también necesita permiso para usar Docker.

| Dirección local | Servicio |
|---|---|
| `http://127.0.0.1:8080/health` | Estado de Cloud y conexión con su base |
| `http://127.0.0.1:8081/health` | Estado de Fog y conexión con su base |
| `http://127.0.0.1:8080/docs` | Documentación de la API de zonas y lecturas |
| `http://127.0.0.1:8080/v1/sync/modo` | Estado activo/standby de Cloud |
| `http://127.0.0.1:8082` | Interfaz de ChirpStack |

El usuario inicial de AgriSmart es `admin`; su clave nueva está en
`Dokers/.env`, variable `ADMIN_INICIAL_CLAVE`. No es la cuenta de ChirpStack.
La cuenta inicial de ChirpStack se administra según su
[guía oficial](https://www.chirpstack.io/docs/getting-started/docker.html).
En una instalación nueva es `admin` / `admin`; cambiarla desde su interfaz.

Cuando Fog da latido, Cloud queda en `standby`; acepta réplicas y lecturas,
pero devuelve HTTP 503 a escrituras de notas de la app. Si cesa el latido durante
45 segundos, Cloud pasa a `activo`. Al volver Fog, recupera las notas y Cloud
regresa a `standby`. Para probar este comportamiento en esta instalación nueva:

```powershell
python Dokers/verificar.py --fog http://127.0.0.1:8081 --iot --failover
```

La prueba detiene temporalmente `latido` y `fog-proxy`, y los vuelve a iniciar
en un bloque de recuperación. Las cuentas de prueba se eliminan; quedan las
marcas de borrado de las notas y las lecturas MQTT identificables como prueba.

Para ejecutar solo Cloud, omitir ambos perfiles. Para Cloud más Fog, usar solo
`--profile fog`. El perfil `iot` requiere también activar `fog`.

## 2. Crear un paquete local (alternativa)

Este paso es opcional: el procedimiento de CloudShell de la siguiente sección
descarga las fuentes de GitHub y crea el paquete dentro de AWS. Para preparar un
paquete desde este equipo, después de guardar los archivos del proyecto:

```powershell
python Dokers/empaquetar.py
```

Se crea `.local/agrismart-replica.tar.gz`. Incluye fuentes, SQL y scripts de AWS;
excluye claves, `.env`, los comprimidos originales y datos de instalaciones previas.
AWS genera sus propias claves dentro de EC2. Esta es una instalación vacía con
las celdas de referencia, no una restauración de usuarios o lecturas anteriores.

## 3. Crear todo en AWS CloudShell

1. Entrar en la consola de AWS con una cuenta habilitada para EC2, VPC, S3,
   CloudFormation, IAM/PassRole y Systems Manager, y abrir CloudShell.
2. Obtener la IPv4 pública del equipo desde el que se probará la app. Se puede
   consultar en el navegador de ese equipo en `https://checkip.amazonaws.com`.
   No obtenerla con `curl` dentro de CloudShell, porque sería la IP de AWS.
3. En la terminal Bash de CloudShell, ejecutar estos comandos en orden:

```bash
REGION=us-east-1
STACK_NAME=agrismart-replica
aws sts get-caller-identity

git clone --depth 1 --single-branch --branch cloudoctavo \
  https://github.com/octavoproyecto22-ui/Agrisamrt.git \
  "$HOME/agrismart-cloudshell"
cd "$HOME/agrismart-cloudshell"
python3 Dokers/empaquetar.py

read -r -p 'IPv4 publica de tu PC (sin /32): ' PUBLIC_IP
bash Dokers/aws/cloudshell.sh \
  "$PWD/.local/agrismart-replica.tar.gz" "$PUBLIC_IP/32" \
  "$REGION" completa "$STACK_NAME"
```

La descarga utiliza la rama `cloudoctavo`, que contiene las fuentes de despliegue.
Si algún comando falla, resolver ese error antes de continuar con el siguiente.
Si ya existe la carpeta `agrismart-cloudshell`, usar otro nombre de carpeta para
una descarga nueva. Como alternativa, se puede subir el paquete de la sección 2,
descomprimirlo y usar su script `Dokers/aws/cloudshell.sh` con los mismos argumentos.

El script crea un bucket privado cifrado para el paquete y un stack
`agrismart-replica` con red nueva, EC2 `t3.large`, disco gp3 cifrado de 40 GiB,
rol de Systems Manager y acceso HTTP 8080/8081 limitado al CIDR indicado. No
requiere VPC, EC2, RDS, par de claves ni servidor Linux previamente configurados.
Dentro de EC2 instala Docker/Compose, crea claves nuevas y arranca los servicios
con systemd. Espera a la verificación funcional antes de marcar el stack listo.

Para desplegar solo Cloud con EC2 `t3.medium`, reemplazar `completa` por `cloud`.
El quinto argumento permite elegir otro nombre de stack. El script rechaza un
nombre ya existente para evitar reemplazar otra instalación.

**Genera cargos** por EC2, almacenamiento EBS/S3, IPv4 pública y transferencia
aplicable. No es una configuración garantizada gratuita. Si falla, se conservan
los recursos para diagnosticar (`--disable-rollback`) y siguen generando cargos.
La plantilla conserva el disco EBS incluso al eliminar el stack: su eliminación
posterior y las copias de seguridad se gestionan explícitamente.

CloudShell es la terminal de administración. Los contenedores quedan en EC2;
[CloudShell no está pensado para procesos permanentes](https://aws.amazon.com/cloudshell/faqs/).
La IP de salida de CloudShell puede ser distinta de la autorizada: las pruebas
públicas se hacen desde el equipo autorizado; en EC2 se prueban por `127.0.0.1`.

## 4. Revisar la instalación en AWS

Al finalizar, el script muestra `CloudUrl`, `FogUrl`, `InstanceId` y el comando
`SsmCommand`. Para consultar las salidas y entrar en Linux desde CloudShell:

```bash
aws cloudformation describe-stacks \
  --stack-name agrismart-replica --region us-east-1 \
  --query 'Stacks[0].Outputs' --output table

INSTANCE_ID=$(aws cloudformation describe-stacks \
  --stack-name agrismart-replica --region us-east-1 \
  --query "Stacks[0].Outputs[?OutputKey=='InstanceId'].OutputValue | [0]" \
  --output text)
aws ssm start-session --target "$INSTANCE_ID" --region us-east-1
```

Dentro de la sesión:

```bash
sudo systemctl status agrismart --no-pager
sudo journalctl -u agrismart -n 80 --no-pager
cd /opt/agrismart-replica
sudo docker compose --env-file Dokers/.env -f Dokers/compose.yaml --profile fog --profile iot ps -a
curl -fsS http://127.0.0.1:8080/health
curl -fsS http://127.0.0.1:8081/health
sudo python3 Dokers/verificar.py --fog http://127.0.0.1:8081 --iot
```

La clave del administrador se consulta **dentro de la sesión de Linux** con:

```bash
sudo grep '^ADMIN_INICIAL_CLAVE=' /opt/agrismart-replica/Dokers/.env
```

No pegarla en chats o logs.
La interfaz ChirpStack, MQTT y el gateway bridge quedan vinculados a loopback;
para acceder a ChirpStack se puede abrir un túnel de Systems Manager al puerto
8082. La conexión de una antena real exige configurar la red y sus dispositivos.

Si el stack falla: consultar sus eventos en CloudFormation, entrar por SSM si
la instancia está disponible y revisar `/var/log/agrismart-bootstrap.log`.
El archivo `Dokers/aws/despliegue-agrismart-replica.txt` de CloudShell conserva
la región y el bucket del intento. No ejecutar otra creación sin revisar el fallo.

## 5. Conectar la app móvil y conservar datos

La app sigue usando las direcciones de `src/config.ts`. Para la réplica de AWS:

```typescript
export const URL_LAN = 'http://IP_PUBLICA_EC2:8081';
export const URL_PUBLICA = 'http://IP_PUBLICA_EC2:8080';
```

Para una prueba local con teléfono, usar la IPv4 LAN de este equipo, abrir los
puertos necesarios en el firewall y cambiar `BIND_IP=0.0.0.0` en `Dokers/.env`;
luego ejecutar de nuevo `docker compose ... up -d`. En AWS la IPv4 puede cambiar
si se detiene y reinicia la instancia; actualizar las direcciones en ese caso.
El acceso inicial es HTTP limitado por CIDR; para uso público se necesita dominio
y HTTPS. Las lecturas de sensores permanecen en Fog: el replicador incluido en
los respaldos intercambia **notas y usuarios**, no lecturas ni trabajos de zonas.

Los datos están en volúmenes Docker. `docker compose ... stop` conserva los datos.
`docker compose ... down` también conserva los volúmenes nombrados; añadir `-v`
los elimina y no forma parte del procedimiento de operación.

## Referencias usadas

- Los `LEEME.txt`, `LEEME2.txt` y archivos Compose de `docker-cloud.tar.gz`.
- Los Compose, Dockerfiles y scripts Linux de `docker-fog.tar.gz`.
- [Docker en Amazon Linux 2023](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-docker.html).
- [Instalación oficial del complemento Docker Compose](https://docs.docker.com/compose/install/linux/).
- [AWS CloudShell y sus límites](https://docs.aws.amazon.com/cloudshell/latest/userguide/limits.html).
