// Pruebas de estrés del servicio de delimitación con k6 — mismas para las tres arquitecturas.
//
//   TIPO=estres       sube la carga por escalones (1 → 128 usuarios) hasta encontrar el punto de quiebre
//   TIPO=pico         salto brusco de 1 a 64 usuarios en 10 s y vuelta a 1 (recuperación tras el pico)
//   TIPO=resistencia  8 usuarios constantes durante 60 min (fugas de memoria, degradación en el tiempo)
//
//   mkdir -p resultados/estres        (ejecutar SIEMPRE desde la raíz del repositorio)
//   k6 run -e URL=http://100.x.y.z:8000 -e ARQ=fog -e TIPO=estres -e TAMANO=1000 pruebas/carga/estres_k6.js
//
// Genera resultados/estres/<arq>-<tipo>-<tamano>.json con p95, p99, tasa de error y trabajos por minuto.
import http from 'k6/http';
import { check } from 'k6';
import { Rate } from 'k6/metrics';

const URL = __ENV.URL;
const ARQ = __ENV.ARQ || 'nd';
const TIPO = __ENV.TIPO || 'estres';
const TAMANO = __ENV.TAMANO || (TIPO === 'resistencia' ? '300' : '1000');
const cuerpo = open(`../../datos/celdas_${TAMANO}.json`);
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
  resistencia: [
    { duration: '2m', target: 8 }, { duration: '60m', target: 8 }, { duration: '1m', target: 0 },
  ],
};

export const options = {
  scenarios: { carga: { executor: 'ramping-vus', startVUs: 1, stages: PERFILES[TIPO], gracefulRampDown: '30s' } },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  // Umbrales comunes (SLO provisionales). k6 marca la prueba como fallida, pero NO la detiene:
  // lo que interesa es en qué escalón se rompen.
  thresholds: { errores: ['rate<0.01'], http_req_duration: ['p(95)<5000'] },
  tags: { arquitectura: ARQ, tipo: TIPO, tamano: TAMANO },
};

export default function () {
  const r = http.post(`${URL}/trabajos`, cuerpo, { headers: { 'Content-Type': 'application/json' }, timeout: '120s' });
  errores.add(r.status !== 200);
  check(r, { 'estado 200': (x) => x.status === 200 });
}

export function handleSummary(datos) {
  const m = datos.metrics;
  const segundos = datos.state.testRunDurationMs / 1000;
  const resumen = {
    arquitectura: ARQ, tipo: TIPO, tamano: Number(TAMANO),
    duracion_s: Math.round(segundos),
    trabajos: m.http_reqs.values.count,
    trabajos_por_min: +(m.http_reqs.values.count / segundos * 60).toFixed(2),
    p95_ms: +m.http_req_duration.values['p(95)'].toFixed(1),
    p99_ms: +m.http_req_duration.values['p(99)'].toFixed(1),
    max_ms: +m.http_req_duration.values.max.toFixed(1),
    tasa_error: +m.errores.values.rate.toFixed(4),
    usuarios_max: m.vus_max.values.max,
    umbrales_cumplidos: Object.values(m).every((x) => !x.thresholds || Object.values(x.thresholds).every((t) => t.ok)),
  };
  return {
    [`resultados/estres/${ARQ}-${TIPO}-${TAMANO}.json`]: JSON.stringify(resumen, null, 2),
    stdout: JSON.stringify(resumen, null, 2) + '\n',
  };
}
