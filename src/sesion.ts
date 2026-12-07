// Sesion de usuario: registro, login y administracion de usuarios contra el servidor fisico (red local) o AWS
// (/v1/sync/auth/* y /v1/sync/admin/*). El token se guarda en el telefono (tabla sync_estado), asi
// la app abre sin internet con la ultima sesion; el servidor la valida cuando hay conexion.
import { useEffect, useState } from 'react';
import { db } from './db';
import { URL_LAN, URL_PUBLICA } from './config';

export type Rol = 'administrador' | 'agricultor';
export type Usuario = { id: string; usuario: string; rol: Rol; activo: boolean; creado_en?: string };

export class ErrorApi extends Error {
  constructor(public estado: number, mensaje: string) { super(mensaje); }
}

// ---------- almacenamiento local ----------
const leer = (k: string) => db.getFirstSync<{ valor: string }>('SELECT valor FROM sync_estado WHERE clave = ?', k)?.valor ?? null;
const guardar = (k: string, v: string) => db.runSync('INSERT OR REPLACE INTO sync_estado (clave, valor) VALUES (?, ?)', k, v);
const quitar = (k: string) => db.runSync('DELETE FROM sync_estado WHERE clave = ?', k);

let token: string | null = leer('sesion_token');
let actual: Usuario | null = (() => { try { return JSON.parse(leer('sesion_usuario') ?? 'null'); } catch { return null; } })();
const oyentes = new Set<() => void>();
const avisar = () => oyentes.forEach((f) => f());

function fijar(t: string | null, u: Usuario | null) {
  token = t; actual = u;
  if (t && u) { guardar('sesion_token', t); guardar('sesion_usuario', JSON.stringify(u)); }
  else { quitar('sesion_token'); quitar('sesion_usuario'); }
  avisar();
}

export function useSesion(): Usuario | null {
  const [, forzar] = useState(0);
  useEffect(() => { const f = () => forzar((n) => n + 1); oyentes.add(f); return () => { oyentes.delete(f); }; }, []);
  return actual;
}

// ---------- llamadas al servidor ----------
// Igual que la sincronizacion: primero el servidor fisico (red local), luego AWS. Se usa el primero que
// responda en /health con la base de datos viva.
async function elegirBase(): Promise<string> {
  for (const base of [URL_LAN, URL_PUBLICA].filter(Boolean)) {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 2500);
    try {
      const r = await fetch(base + '/health', { signal: ctl.signal });
      if (r.ok && (await r.json()).base_datos) return base;
    } catch { /* probar el siguiente */ } finally { clearTimeout(t); }
  }
  throw new ErrorApi(0, 'No hay conexion con el servidor. Revisa tu internet o la red local e intenta de nuevo.');
}

async function llamar<T>(ruta: string, op: { metodo?: string; cuerpo?: unknown; auth?: boolean } = {}): Promise<T> {
  const base = await elegirBase();
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 12000);
  let r: Response;
  try {
    r = await fetch(base + ruta, {
      method: op.metodo ?? 'GET', signal: ctl.signal,
      headers: { 'Content-Type': 'application/json', ...(op.auth && token ? { Authorization: 'Bearer ' + token } : {}) },
      body: op.cuerpo === undefined ? undefined : JSON.stringify(op.cuerpo),
    });
  } catch {
    throw new ErrorApi(0, 'No hay conexion con el servidor. Revisa tu internet e intenta de nuevo.');
  } finally {
    clearTimeout(t);
  }
  if (r.ok) return (await r.json()) as T;
  const d = (await r.json().catch(() => ({}))) as { detail?: unknown };
  let msg = `Error ${r.status}`;
  if (typeof d.detail === 'string') msg = d.detail;
  else if (Array.isArray(d.detail)) {   // validacion de FastAPI/pydantic
    msg = d.detail.map((x: { msg?: string }) => (x.msg ?? '').replace(/^Value error, /, '')).filter(Boolean).join('. ') || msg;
  }
  if (r.status === 401 && op.auth) fijar(null, null);      // sesion vencida o cuenta desactivada
  throw new ErrorApi(r.status, msg);
}

type Sesion = { token: string; usuario: Usuario };

export async function registrar(usuario: string, clave: string) {
  const s = await llamar<Sesion>('/v1/sync/auth/registro', { metodo: 'POST', cuerpo: { usuario, clave } });
  fijar(s.token, s.usuario);
}
export async function entrar(usuario: string, clave: string) {
  const s = await llamar<Sesion>('/v1/sync/auth/login', { metodo: 'POST', cuerpo: { usuario, clave } });
  fijar(s.token, s.usuario);
}
export function salir() { fijar(null, null); }

// Al abrir la app: confirma el rol actual. Sin red conserva la sesion guardada.
export async function refrescarSesion() {
  if (!token) return;
  try {
    const { usuario } = await llamar<{ usuario: Usuario }>('/v1/sync/auth/yo', { auth: true });
    fijar(token, usuario);
  } catch { /* sin red: se queda la sesion guardada; si fue 401 llamar() ya la cerro */ }
}

// ---------- administracion (solo rol administrador; el servidor lo vuelve a comprobar) ----------
export const listarUsuarios = async () =>
  (await llamar<{ usuarios: Usuario[] }>('/v1/sync/admin/usuarios', { auth: true })).usuarios;
export const crearUsuario = (usuario: string, clave: string, rol: Rol) =>
  llamar<{ usuario: Usuario }>('/v1/sync/admin/usuarios', { metodo: 'POST', cuerpo: { usuario, clave, rol }, auth: true });
export const editarUsuario = (id: string, cambios: { usuario?: string; clave?: string; rol?: Rol; activo?: boolean }) =>
  llamar<{ usuario: Usuario }>(`/v1/sync/admin/usuarios/${id}`, { metodo: 'PATCH', cuerpo: cambios, auth: true });
export const borrarUsuario = (id: string) =>
  llamar<{ ok: boolean }>(`/v1/sync/admin/usuarios/${id}`, { metodo: 'DELETE', auth: true });
