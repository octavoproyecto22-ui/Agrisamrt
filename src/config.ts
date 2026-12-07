// Direcciones del servidor. La app prueba primero la LAN (sirve sin internet) y luego la publica.
export const URL_LAN = 'http://172.16.40.249';
export const URL_PUBLICA = 'http://3.150.156.221'; // EC2 en AWS (IP elastica)
export const INTERVALO_MS = 60_000; // cada cuanto sincroniza cuando todo va bien
