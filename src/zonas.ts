// Solicitudes de zonas de manejo (POST /v1/zonas). Se guardan en el telefono y se envian cuando
// hay servidor: sin conexion la solicitud queda "pendiente" y no se pierde. Es independiente de
// la cola de notas (esa usa /v1/sync/push); el calculo ocurre en el servidor.
import * as Crypto from 'expo-crypto';
import { db } from './db';

db.execSync(`
CREATE TABLE IF NOT EXISTS zonas_solicitudes (
    id TEXT PRIMARY KEY, params TEXT NOT NULL, estado TEXT NOT NULL DEFAULT 'pendiente',
    respuesta TEXT, error TEXT, creado_en INTEGER NOT NULL
);
`);

export type ParamsZonas = {
  k: number;
  metodo: 'kmeans' | 'kmeans_tamano';
  holgura: number;          // fraccion, 0.15 = +-15 % sobre el tamano medio
  peso_espacial: number;
  variables: string[];
  semilla: number;
};
export type RespuestaZonas = {
  trabajo_id: string; metodo: string; k: number;
  asignaciones: { id: string; zona: number }[];
  metricas: { tamanos?: number[]; silueta?: number; cumplimiento_tamanos?: number; varianza_intra_relativa?: number };
  tiempo_total_ms: number; arquitectura: string; nodo: string;
};
export type Solicitud = {
  id: string; params: ParamsZonas; estado: 'pendiente' | 'listo' | 'error';
  respuesta: RespuestaZonas | null; error: string | null; creado_en: number;
};

type Fila = { id: string; params: string; estado: string; respuesta: string | null; error: string | null; creado_en: number };
const aSolicitud = (f: Fila): Solicitud => ({
  id: f.id, params: JSON.parse(f.params), estado: f.estado as Solicitud['estado'],
  respuesta: f.respuesta ? JSON.parse(f.respuesta) : null, error: f.error, creado_en: f.creado_en,
});

export async function solicitarZonas(p: ParamsZonas): Promise<string> {
  const id = Crypto.randomUUID();
  await db.runAsync('INSERT INTO zonas_solicitudes (id, params, creado_en) VALUES (?, ?, ?)', id, JSON.stringify(p), Date.now());
  return id;
}

export async function listarSolicitudes(): Promise<Solicitud[]> {
  const filas = await db.getAllAsync<Fila>('SELECT * FROM zonas_solicitudes ORDER BY creado_en DESC LIMIT 20');
  return filas.map(aSolicitud);
}

export async function borrarSolicitud(id: string) {
  await db.runAsync('DELETE FROM zonas_solicitudes WHERE id = ?', id);
}

const VARS = 'id, lat, lon, ph, nitrogeno, carbono_organico, arcilla, arena, limo, fosforo, potasio';

// Lo llama el ciclo de sincronizacion cuando ya hay servidor. Nunca lanza: si algo falla, la
// solicitud sigue pendiente y se reintenta en el siguiente ciclo.
export async function procesarZonas(base: string) {
  const pendientes = await db.getAllAsync<Fila>("SELECT * FROM zonas_solicitudes WHERE estado = 'pendiente' ORDER BY creado_en");
  for (const f of pendientes) {
    const p: ParamsZonas = JSON.parse(f.params);
    const todas = await db.getAllAsync<Record<string, number | string | null>>(`SELECT ${VARS} FROM celdas`);
    const celdas = todas.filter((c) => p.variables.every((v) => c[v] != null));
    const n = celdas.length;
    if (n < Math.max(2, p.k)) {
      await db.runAsync("UPDATE zonas_solicitudes SET estado = 'error', error = ? WHERE id = ?",
        `Solo hay ${n} celdas con datos para ${p.k} zonas`, f.id);
      continue;
    }
    const cuerpo: Record<string, unknown> = {
      celdas, k: p.k, metodo: p.metodo, variables: p.variables,
      peso_espacial: p.peso_espacial, semilla: p.semilla, etiqueta_experimento: 'app-movil',
    };
    if (p.metodo !== 'kmeans') {
      cuerpo.tamano_min = Math.max(1, Math.floor((n / p.k) * (1 - p.holgura)));
      cuerpo.tamano_max = Math.ceil((n / p.k) * (1 + p.holgura));
    }
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 90000);
    try {
      const r = await fetch(base + '/v1/zonas', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(cuerpo), signal: ctl.signal,
      });
      if (r.ok) {
        await db.runAsync("UPDATE zonas_solicitudes SET estado = 'listo', respuesta = ?, error = NULL WHERE id = ?",
          JSON.stringify(await r.json()), f.id);
      } else if (r.status === 422 || r.status === 409) {       // la solicitud es invalida: reintentar no sirve
        const d = (await r.json().catch(() => ({}))) as { detail?: unknown };
        const txt = typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail ?? r.status);
        await db.runAsync("UPDATE zonas_solicitudes SET estado = 'error', error = ? WHERE id = ?", txt.slice(0, 200), f.id);
      } else {
        return;                                                // 5xx / standby: se reintenta despues
      }
    } catch {
      return;                                                  // sin red o tiempo agotado: sigue pendiente
    } finally {
      clearTimeout(t);
    }
  }
}
