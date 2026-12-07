# AgriSmart - app móvil (Expo)

App en **TypeScript** con React Native y Expo (SDK 58). Sincroniza notas, zonas y sensores con el
servidor físico (Fog) y con AWS (Cloud).

## Estructura

```
App.tsx              navegación principal
src/config.ts        direcciones de los servidores
src/sync.ts          sincronización push/pull con la sync-api
src/sesion.ts        registro, login y administración de usuarios
src/db.ts            base local SQLite (expo-sqlite)
src/zonas.ts         cálculo de zonas de manejo
src/pantallas/       Acceso, Admin, Notas, Parcela, Sensores, Zonas, ZonasHub, MapaZonas
app.json / eas.json  configuración de Expo y del APK
```

## Servidores (src/config.ts)

| Constante | Valor | Uso |
|---|---|---|
| URL_LAN | http://172.16.40.249 | Servidor físico en la red de la UTC (se prueba primero) |
| URL_PUBLICA | http://3.150.156.221 | EC2 en AWS (si la red local no responde) |

Si el servidor físico cambia de IP, se cambia solo `URL_LAN`.

## Ejecutar

```powershell
npm install
npx expo start
```

Escanear el QR con Expo Go, o generar el APK:

```powershell
npx eas-cli login
npx eas-cli build -p android --profile preview
```

## Subir a GitHub

```powershell
git init
git add .
git commit -m "AgriSmart app movil"
git branch -M main
git remote add origin https://github.com/octavoproyecto22-ui/Agrisamrt.git
git push -u origin main
```

No subir `.env`, llaves ni contraseñas (el `.gitignore` ya excluye `node_modules/`, `.expo/` y `.env`).

## Réplica Docker y despliegue desde cero en AWS

La guía [Dokers/LEEME.md](Dokers/LEEME.md) explica cómo levantar Cloud, Fog e IoT,
verificar la sincronización y crear una instalación nueva de Linux en AWS mediante
CloudShell. Los comandos utilizan las fuentes de `Dokers/`, sin reutilizar las
claves de los comprimidos originales.
