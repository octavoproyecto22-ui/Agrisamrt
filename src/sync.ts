import * as Crypto from 'expo-crypto';
import { db, deviceId } from './db';
import { URL_LAN, URL_PUBLICA, INTERVALO_MS } from './config';
import { procesarZonas } from './zonas';

// ---------- estado observable (lo usa la pantalla) ----------
export type Estado = {
  base: string | null;        // servidor con el que se hablo la ultima vez (null = sin conexion)
  servidor: string | null;    // nombre que informa el servidor: 'edge' o 'aws'
  ultimaSync: number | null;
  error: string | null;
  sincronizando: boolean;
};
let estado: Estado = { base: null, servidor: null, ultimaSync: null, error: null, sincronizando: false };
const oyentes = new Set<(e: Estado) => void>();
function emitir(parcial: Partial<Estado>) {
  estado = { ...estado, ...parcial };
  oyentes.forEach((f) => f(estado));
}
export function suscribir(f: (e: Estado) => void) {
  oyentes.add(f);
  f(estado);
  return () => { oyentes.delete(f); };
}

// ---------- utilidades ----------
async function http(base: string, ruta: string, init?: RequestInit, ms = 4000) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), ms);
  try { return await fetch(base + ruta, { ...init, signal: ctl.signal }); }
  finally { clearTimeout(t); }
}
// El servidor da microsegundos; Date.parse solo asegura milisegundos.
const msDe = (ts: string) => Date.parse(ts.replace(/(\.\d{3})\d+/, '$1'));
const CERO = '00000000-0000-0000-0000-000000000000';

// ---------- 1) escribir: tabla local + cola, en una sola transaccion ----------
type Op = 'upsert' | 'delete';

async function encolar(id: string, op: Op, datos: object, versionLocal: number) {
  const previa = await db.getFirstAsync<{ op_id: string; op: string }>(
    "SELECT op_id, op FROM outbox WHERE tabla = 'notas_campo' AND id_fila = ? AND estado = 'pendiente' ORDER BY creado_en DESC LIMIT 1", id);
  if (previa && op === 'upsert' && previa.op === 'upsert') {
    // Editar de nuevo algo que aun no se envio: se actualiza la misma operacion (si no, la 2a
    // chocaria con la version que genera la 1a).
    await db.runAsync('UPDATE outbox SET datos = ? WHERE op_id = ?', JSON.stringify(datos), previa.op_id);
    return;
  }
  if (previa) {
    await db.runAsync("DELETE FROM outbox WHERE tabla = 'notas_campo' AND id_fila = ? AND estado = 'pendiente'", id);
  }
  await db.runAsync(
    "INSERT INTO outbox (op_id, tabla, id_fila, op, base_version, datos, creado_en) VALUES (?, 'notas_campo', ?, ?, ?, ?, ?)",
    Crypto.randomUUID(), id, op, versionLocal, JSON.stringify(datos), Date.now());
}

export async function guardarNota(n: { id?: string; celda_id: string | null; texto: string }) {
  const id = n.id ?? Crypto.randomUUID();
  await db.withTransactionAsync(async () => {
    const f = await db.getFirstAsync<{ version: number }>('SELECT version FROM notas_campo WHERE id = ?', id);
    const v = f?.version ?? 0;
    await db.runAsync(
      `INSERT INTO notas_campo (id, celda_id, texto, version, pendiente) VALUES (?, ?, ?, ?, 1)
       ON CONFLICT(id) DO UPDATE SET texto = excluded.texto, celda_id = excluded.celda_id, pendiente = 1`,
      id, n.celda_id, n.texto, v);
    await encolar(id, 'upsert', { celda_id: n.celda_id, texto: n.texto }, v);
  });
  void ciclo();
}

export async function borrarNota(id: string) {
  await db.withTransactionAsync(async () => {
    const f = await db.getFirstAsync<{ version: number }>('SELECT version FROM notas_campo WHERE id = ?', id);
    if (!f) return;
    await db.runAsync('UPDATE notas_campo SET borrado = 1, pendiente = 1 WHERE id = ?', id);
    await encolar(id, 'delete', {}, f.version);
  });
  void ciclo();
}

// ---------- 2) a que servidor hablar: LAN primero, luego la publica ----------
async function elegirServidor(): Promise<string | null> {
  for (const base of [URL_LAN, URL_PUBLICA].filter(Boolean)) {
    try {
      const r = await http(base, '/health', undefined, 2500);
      if (r.ok && (await r.json()).base_datos) return base;
    } catch { /* probar el siguiente */ }
  }
  return null;
}

// ---------- 3) empujar la cola (FIFO, por lotes). Reenviar es seguro: el servidor es idempotente por op_id ----------
async function empujar(base: string) {
  for (;;) {
    const lote = await db.getAllAsync<any>("SELECT * FROM outbox WHERE estado = 'pendiente' ORDER BY creado_en LIMIT 50");
    if (!lote.length) return;
    const r = await http(base, '/v1/sync/push', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_id: deviceId(), cambios: lote.map((o) => ({
        op_id: o.op_id, tabla: o.tabla, id: o.id_fila, op: o.op,
        base_version: o.base_version, datos: JSON.parse(o.datos) })) }),
    }, 15000);
    if (!r.ok) throw new Error('push ' + r.status);          // 503 standby, red caida... -> reintento con espera
    const { resultados } = await r.json();
    await db.withTransactionAsync(async () => {
      for (const x of resultados) {
        const op = lote.find((o: any) => o.op_id === x.op_id);
        if (!op) continue;
        if (x.estado === 'aplicado' || x.estado === 'duplicado') {
          const actual = await db.getFirstAsync<{ datos: string }>('SELECT datos FROM outbox WHERE op_id = ?', x.op_id);
          if (actual && actual.datos !== op.datos) {
            // la nota se edito mientras viajaba: la operacion sigue pendiente, sobre la version nueva
            await db.runAsync('UPDATE outbox SET base_version = ? WHERE op_id = ?', x.version, x.op_id);
            await db.runAsync('UPDATE notas_campo SET version = ? WHERE id = ?', x.version, op.id_fila);
          } else {
            await db.runAsync('DELETE FROM outbox WHERE op_id = ?', x.op_id);
            await db.runAsync('UPDATE notas_campo SET version = ?, pendiente = 0 WHERE id = ?', x.version, op.id_fila);
          }
        } else {
          await db.runAsync('UPDATE outbox SET estado = ? WHERE op_id = ?', x.estado, x.op_id);   // conflicto | error
        }
      }
    });
  }
}

// ---------- 4) traer cambios: cursor + solapamiento (el reloj que ordena es el del servidor) ----------
async function traer(base: string) {
  const get = async (k: string) => (await db.getFirstAsync<{ valor: string }>('SELECT valor FROM sync_estado WHERE clave = ?', k))?.valor;
  const set = (k: string, v: string) => db.runAsync('INSERT OR REPLACE INTO sync_estado (clave, valor) VALUES (?, ?)', k, v);
  let ts = (await get('cursor_ts')) ?? '1970-01-01T00:00:00+00:00';
  let id = (await get('cursor_id')) ?? CERO;
  const rewind = (ms: number) => { ts = new Date(msDe(ts) - ms).toISOString(); id = CERO; };
  const servidorPrevio = await get('servidor');
  let primera = true;
  for (;;) {
    const r = await http(base, `/v1/sync/pull?ts=${encodeURIComponent(ts)}&id=${id}&limite=500`);
    if (!r.ok) throw new Error('pull ' + r.status);
    const d = await r.json();
    if (primera) {      // cambio de servidor (failover/failback): retroceder 10 min; si no, 5 s
      rewind(servidorPrevio && servidorPrevio !== d.servidor ? 600000 : 5000);
      primera = false;
      continue;         // repetir la 1a pagina con el cursor retrocedido
    }
    await db.withTransactionAsync(async () => {
      for (const n of d.cambios) {
        // solo se aplica si trae version mayor a la local y no hay cambios locales pendientes de esa nota
        await db.runAsync(
          `INSERT INTO notas_campo (id, celda_id, texto, version, borrado, pendiente) VALUES (?, ?, ?, ?, ?, 0)
           ON CONFLICT(id) DO UPDATE SET celda_id = excluded.celda_id, texto = excluded.texto,
             version = excluded.version, borrado = excluded.borrado
           WHERE excluded.version > notas_campo.version AND notas_campo.pendiente = 0`,
          n.id, n.celda_id, n.texto, n.version, n.borrado ? 1 : 0);
      }
      if (d.cursor) { await set('cursor_ts', d.cursor.ts); await set('cursor_id', d.cursor.id); ts = d.cursor.ts; id = d.cursor.id; }
      await set('servidor', d.servidor);
    });
    emitir({ servidor: d.servidor });
    if (!d.hay_mas) break;
  }
}

// ---------- 5) celdas (snapshot) y lecturas (ultimas 48 h): solo lectura, claves naturales ----------
let forzarCeldas = false;
export function refrescarCeldas() { forzarCeldas = true; void ciclo(); }

async function catalogos(base: string) {
  const vacia = ((await db.getFirstAsync<{ c: number }>('SELECT count(*) AS c FROM celdas'))?.c ?? 0) === 0;
  if (vacia || forzarCeldas) {
    const r = await http(base, '/v1/sync/celdas', undefined, 30000);
    if (!r.ok) throw new Error('celdas ' + r.status);
    const { celdas } = await r.json();
    await db.withTransactionAsync(async () => {
      for (const c of celdas) {
        await db.runAsync(
          `INSERT OR REPLACE INTO celdas (id, lat, lon, ph, nitrogeno, carbono_organico, arcilla, arena, limo, fosforo, potasio)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
          c.id, c.lat, c.lon, c.ph, c.nitrogeno, c.carbono_organico, c.arcilla, c.arena, c.limo, c.fosforo, c.potasio);
      }
    });
    forzarCeldas = false;
  }
  const r2 = await http(base, '/v1/sync/lecturas?horas=48', undefined, 30000);
  if (!r2.ok) throw new Error('lecturas ' + r2.status);
  const { lecturas } = await r2.json();
  await db.withTransactionAsync(async () => {
    for (const l of lecturas) {
      await db.runAsync(
        `INSERT OR REPLACE INTO lecturas (nodo_id, secuencia, medido_en, humedad_suelo, temperatura_suelo, temperatura_aire, humedad_aire, bateria_v)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
        l.nodo_id, l.secuencia, l.medido_en, l.humedad_suelo, l.temperatura_suelo, l.temperatura_aire, l.humedad_aire, l.bateria_v);
    }
  });
}

// ---------- 6) ciclo con espera exponencial + jitter ----------
let intento = 0, corriendo = false, pedido = false;
let temporizador: ReturnType<typeof setTimeout> | null = null;
function programar(ms: number) {
  if (temporizador) clearTimeout(temporizador);
  temporizador = setTimeout(ciclo, ms);
}

export async function ciclo() {
  if (corriendo) { pedido = true; return; }   // si ya hay un ciclo, repetir apenas termine
  corriendo = true;
  emitir({ sincronizando: true });
  try {
    const base = await elegirServidor();
    if (!base) throw new Error('sin servidor');
    await empujar(base);
    await traer(base);
    await catalogos(base);
    await procesarZonas(base);        // solicitudes de zonas hechas sin conexion
    intento = 0;
    emitir({ base, ultimaSync: Date.now(), error: null });
    programar(INTERVALO_MS);
  } catch (e) {
    intento += 1;
    emitir({ base: null, error: e instanceof Error ? e.message : String(e) });
    programar(Math.min(120, 2 ** intento) * 1000 * (0.5 + Math.random() / 2));
  } finally {
    corriendo = false;
    emitir({ sincronizando: false });
    if (pedido) { pedido = false; programar(500); }
  }
}
