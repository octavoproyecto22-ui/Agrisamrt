// Fase 1 · Estrés HTTP contra el servicio de prueba (sin el sistema). Igual en los tres grupos.
//   TIPO=estres       escalones de 1 a 128 usuarios (punto de quiebre)
//   TIPO=pico         salto de 1 a 64 usuarios en 10 s y vuelta a 1
//   TIPO=resistencia  8 usuarios durante 30 min
// Cada petición hace /cpu?iter=20000 (trabajo de CPU fijo); 1 de cada 10 hace /memoria?mb=50.
//   mkdir -p resultados/infra/<arq>     (ejecutar desde la raíz del repositorio)
//   k6 run -e URL=http://100.x.y.z:8000 -e ARQ=<arq> -e TIPO=estres pruebas/infra/estres_infra_k6.js
import http from 'k6/http';
import { check } from 'k6';
import { Rate } from 'k6/metrics';

const URL = __ENV.URL;
const ARQ = __ENV.ARQ || 'nd';
const TIPO = __ENV.TIPO || 'estres';
const errores = new Rate('errores');

const PERFILES = {
  estres: [
    { duration: '1m', target: 1 }, { duration: '2m', target: 8 }, { duration: '3m', target: 32 },
    { duration: '3m', target: 64 }, { duration: '3m', target: 128 }, { duration: '2m', target: 128 },
    { duration: '1m', target: 0 },
  ],
  pico: [
    { duration: '1m', target: 1 }, { duration: '10s', target: 64 }, { duration: '1m', target: 64 },
    { duration: '10s', target: 1 }, { duration: '2m', target: 1 },
  ],
  resistencia: [{ duration: '1m', target: 8 }, { duration: '30m', target: 8 }, { duration: '30s', target: 0 }],
};

export const options = {
  scenarios: { carga: { executor: 'ramping-vus', startVUs: 1, stages: PERFILES[TIPO], gracefulRampDown: '30s' } },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  thresholds: { errores: ['rate<0.01'], http_req_duration: ['p(95)<2000'] },
  tags: { arquitectura: ARQ, tipo: TIPO },
};

export default function () {
  const ruta = Math.random() < 0.1 ? '/memoria?mb=50' : '/cpu?iter=20000';
  const r = http.get(`${URL}${ruta}`, { timeout: '60s' });
  errores.add(r.status !== 200);
  check(r, { 'estado 200': (x) => x.status === 200 });
}

export function handleSummary(datos) {
  const m = datos.metrics;
  const seg = datos.state.testRunDurationMs / 1000;
  const r = {
    arquitectura: ARQ, tipo: TIPO, duracion_s: Math.round(seg),
    peticiones: m.http_reqs.values.count,
    peticiones_por_s: +(m.http_reqs.values.count / seg).toFixed(2),
    p95_ms: +m.http_req_duration.values['p(95)'].toFixed(1),
    p99_ms: +m.http_req_duration.values['p(99)'].toFixed(1),
    max_ms: +m.http_req_duration.values.max.toFixed(1),
    tasa_error: +m.errores.values.rate.toFixed(4),
    usuarios_max: m.vus_max.values.max,
  };
  return { [`resultados/infra/${ARQ}/estres-${TIPO}.json`]: JSON.stringify(r, null, 2), stdout: JSON.stringify(r, null, 2) + '\n' };
}
