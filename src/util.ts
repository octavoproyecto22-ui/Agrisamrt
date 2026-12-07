// Utilidades compartidas: variables de suelo, colores y fechas.
export type Celda = {
  id: string; lat: number; lon: number;
  ph: number | null; nitrogeno: number | null; carbono_organico: number | null;
  arcilla: number | null; arena: number | null; limo: number | null;
  fosforo: number | null; potasio: number | null;
};

export const VARS_SUELO = [
  { k: 'ph', nombre: 'pH', unidad: '' },
  { k: 'nitrogeno', nombre: 'Nitrogeno', unidad: 'g/kg' },
  { k: 'carbono_organico', nombre: 'Carbono organico', unidad: 'g/kg' },
  { k: 'arcilla', nombre: 'Arcilla', unidad: '%' },
  { k: 'arena', nombre: 'Arena', unidad: '%' },
  { k: 'limo', nombre: 'Limo', unidad: '%' },
  { k: 'fosforo', nombre: 'Fosforo (sintetico)', unidad: 'mg/kg' },
  { k: 'potasio', nombre: 'Potasio (sintetico)', unidad: 'cmol/kg' },
] as const;
export type VarSuelo = (typeof VARS_SUELO)[number]['k'];

export const fmt = (v: number | null | undefined, d = 2) => (v == null || Number.isNaN(v) ? '-' : v.toFixed(d));

// Escala secuencial de 3 puntos: claro -> verde -> verde oscuro. t en [0, 1].
const PUNTOS = [[247, 252, 185], [49, 163, 84], [0, 69, 41]];
export function colorEscala(t: number): string {
  const x = Math.max(0, Math.min(1, t)) * 2;
  const i = Math.min(1, Math.floor(x));
  const f = x - i;
  const [a, b] = [PUNTOS[i], PUNTOS[i + 1]];
  const c = a.map((v, j) => Math.round(v + (b[j] - v) * f));
  return `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
}

// Color distinto por zona (angulo aureo para que zonas vecinas no se parezcan).
export const colorZona = (z: number) => `hsl(${Math.round((z * 137.5) % 360)}, 65%, 52%)`;

// El servidor da microsegundos; Date.parse solo asegura milisegundos.
export function parseTs(ts: string): number {
  return Date.parse(ts.replace(/(\.\d{3})\d+/, '$1'));
}
