import * as SQLite from 'expo-sqlite';
import * as Crypto from 'expo-crypto';

export const db = SQLite.openDatabaseSync('agrismart.db');

// Tablas locales (Fase 2, paso 4). Todo se crea solo la primera vez.
db.execSync(`
PRAGMA journal_mode = WAL;
CREATE TABLE IF NOT EXISTS celdas (
    id TEXT PRIMARY KEY, lat REAL, lon REAL, ph REAL, nitrogeno REAL,
    carbono_organico REAL, arcilla REAL, arena REAL, limo REAL, fosforo REAL, potasio REAL
);
CREATE TABLE IF NOT EXISTS lecturas (
    nodo_id TEXT NOT NULL, secuencia INTEGER NOT NULL, medido_en TEXT NOT NULL,
    humedad_suelo REAL, temperatura_suelo REAL, temperatura_aire REAL,
    humedad_aire REAL, ph REAL, bateria_v REAL,
    PRIMARY KEY (nodo_id, secuencia)
);
CREATE TABLE IF NOT EXISTS notas_campo (
    id TEXT PRIMARY KEY, celda_id TEXT, texto TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 0,
    borrado INTEGER NOT NULL DEFAULT 0,
    pendiente INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS outbox (
    op_id TEXT PRIMARY KEY, tabla TEXT NOT NULL, id_fila TEXT NOT NULL, op TEXT NOT NULL,
    base_version INTEGER NOT NULL, datos TEXT NOT NULL, creado_en INTEGER NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendiente'
);
CREATE TABLE IF NOT EXISTS sync_estado (clave TEXT PRIMARY KEY, valor TEXT);
`);

try { db.execSync('ALTER TABLE lecturas ADD COLUMN ph REAL;'); } catch { /* ya existe */ }

// Identificador de este telefono: se genera una vez y se conserva.
export function deviceId(): string {
  const f = db.getFirstSync<{ valor: string }>('SELECT valor FROM sync_estado WHERE clave = ?', 'device_id');
  if (f) return f.valor;
  const id = Crypto.randomUUID();
  db.runSync('INSERT INTO sync_estado (clave, valor) VALUES (?, ?)', 'device_id', id);
  return id;
}
