// HTML del mapa de la parcela para el WebView: Leaflet + mapa base OpenStreetMap y, encima, una capa
// de calor de suelo de SoilGrids (WMS de ISRIC). La capa de suelo se pone/quita sin recargar la pagina
// con window.setSuelo(propiedad, profundidad). Si el WMS falla avisa a la app y deja el mapa normal.

export const WMS_BASE = 'https://maps.isric.org/mapserv?map=/map/'; // + <propiedad>.map  (ver docs/SOILGRIDS_WMS.md)

export const PROPIEDADES = [
  { k: 'soc', nombre: 'Carbono organico', unidad: 'dg/kg' },
  { k: 'phh2o', nombre: 'pH (agua)', unidad: 'pH x 10' },
  { k: 'clay', nombre: 'Arcilla', unidad: 'g/kg' },
  { k: 'sand', nombre: 'Arena', unidad: 'g/kg' },
] as const;
export type Propiedad = (typeof PROPIEDADES)[number]['k'];

export const PROFUNDIDADES = ['0-5cm', '5-15cm', '15-30cm', '30-60cm', '60-100cm', '100-200cm'] as const;
export type Profundidad = (typeof PROFUNDIDADES)[number];

export const nombreCapa = (p: Propiedad, d: Profundidad) => `${p}_${d}_mean`;

// Leyenda oficial de la capa (PNG vertical), la misma que sirve el WMS.
export const urlLeyenda = (p: Propiedad, d: Profundidad) =>
  `${WMS_BASE}${p}.map&version=1.3.0&service=WMS&request=GetLegendGraphic&sld_version=1.1.0` +
  `&layer=${nombreCapa(p, d)}&format=image/png&STYLE=default`;

export type OpcionesMapa = {
  lat: number; lon: number; zoom: number;
  caja: [number, number, number, number] | null;   // [sur, oeste, norte, este] de las celdas de la parcela
};

export function htmlMapa(o: OpcionesMapa): string {
  return `<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>html,body,#m{height:100%;margin:0;background:#e8efe8}</style></head>
<body><div id="m"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
var post = function (m) { if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify(m)); };
var suelo = null;
window.setSuelo = function () {};                      // se redefine si Leaflet carga
if (typeof L === 'undefined') {
  post({ t: 'sin_leaflet' });                          // sin internet: la app muestra su aviso
} else {
  var mapa = L.map('m', { zoomControl: true }).setView([${o.lat}, ${o.lon}], ${o.zoom});
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19, attribution: '&copy; OpenStreetMap'
  }).addTo(mapa);
  ${o.caja ? `L.rectangle([[${o.caja[0]}, ${o.caja[1]}], [${o.caja[2]}, ${o.caja[3]}]],
    { color: '#1b5e20', weight: 2, fill: false }).addTo(mapa);
  mapa.fitBounds([[${o.caja[0]}, ${o.caja[1]}], [${o.caja[2]}, ${o.caja[3]}]], { padding: [24, 24] });` : ''}
  post({ t: 'listo' });

  window.setSuelo = function (prop, prof) {
    if (suelo) { mapa.removeLayer(suelo); suelo = null; }
    if (!prop) { post({ t: 'suelo_off' }); return; }
    var capa = prop + '_' + prof + '_mean';
    var ok = 0, mal = 0, avisado = false;
    var falla = function (why) {
      if (avisado || suelo !== capaWms) return;          // ya avisado, o es una capa que ya se cambio
      avisado = true;
      mapa.removeLayer(suelo); suelo = null;
      post({ t: 'wms_error', capa: capa, motivo: why });
    };
    var capaWms = L.tileLayer.wms('${WMS_BASE}' + prop + '.map', {
      layers: capa, styles: 'default', format: 'image/png', transparent: true, version: '1.3.0',
      opacity: 0.7, attribution: 'SoilGrids 2.0 &copy; ISRIC (CC BY 4.0)'
    });
    capaWms.on('tileload', function () { ok++; if (ok === 1) post({ t: 'suelo_ok', capa: capa }); });
    capaWms.on('tileerror', function () { mal++; if (ok === 0 && mal >= 2) falla('tiles'); });
    suelo = capaWms.addTo(mapa);
    setTimeout(function () { if (ok === 0) falla('tiempo'); }, 12000);   // ni un tile en 12 s
  };
}
</script></body></html>`;
}
