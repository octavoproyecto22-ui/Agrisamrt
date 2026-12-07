// Direcciones del servidor. La app prueba primero la LAN (sirve sin internet) y luego la publica.
export const URL_LAN = 'http://172.16.119.254:8081';
export const URL_PUBLICA = 'http://172.16.119.254:8080'; // EC2 en AWS (IP elastica)
export const INTERVALO_MS = 60_000; // cada cuanto sincroniza cuando todo va bien
