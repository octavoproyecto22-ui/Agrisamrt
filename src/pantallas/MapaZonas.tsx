// Mapa de la parcela con interruptor: mapa normal (OpenStreetMap) <-> mapa de calor de suelo
// (SoilGrids por WMS). La capa de suelo se carga al activarla, sin recargar el mapa; si el WMS falla
// se muestra un aviso y se vuelve al mapa normal. Requiere internet (los mapas vienen de la red).
import { useEffect, useMemo, useRef, useState } from 'react';
import { Image, Text, View } from 'react-native';
import { WebView, WebViewMessageEvent } from 'react-native-webview';
import { db } from '../db';
import { Caja, Chip, u } from '../ui';
import { PROFUNDIDADES, PROPIEDADES, Profundidad, Propiedad, htmlMapa, urlLeyenda } from '../mapaHtml';

type Caja4 = [number, number, number, number];
const COTOPAXI = { lat: -0.93, lon: -78.62 };   // centro por defecto si todavia no hay celdas en el telefono

export default function MapaZonas() {
  const web = useRef<WebView>(null);
  const [caja, setCaja] = useState<Caja4 | null | undefined>(undefined);   // undefined = leyendo la BD
  const [suelo, setSuelo] = useState(false);
  const [prop, setProp] = useState<Propiedad>('soc');
  const [prof, setProf] = useState<Profundidad>('0-5cm');
  const [listo, setListo] = useState(false);
  const [aviso, setAviso] = useState<string | null>(null);
  const [cargandoSuelo, setCargandoSuelo] = useState(false);
  const [sinLeyenda, setSinLeyenda] = useState(false);

  useEffect(() => {
    void db.getFirstAsync<{ s: number | null; w: number | null; n: number | null; e: number | null }>(
      'SELECT min(lat) AS s, min(lon) AS w, max(lat) AS n, max(lon) AS e FROM celdas').then((f) => {
      setCaja(f && f.s != null && f.w != null && f.n != null && f.e != null ? [f.s, f.w, f.n, f.e] : null);
    });
  }, []);

  // El HTML se arma una sola vez (si cambiara, el WebView recargaria todo el mapa).
  const html = useMemo(() => (caja === undefined ? null : htmlMapa({
    lat: caja ? (caja[0] + caja[2]) / 2 : COTOPAXI.lat, lon: caja ? (caja[1] + caja[3]) / 2 : COTOPAXI.lon,
    zoom: caja ? 14 : 8, caja })), [caja]);

  // Cada cambio de interruptor/propiedad/profundidad se aplica en caliente dentro del mapa ya abierto.
  useEffect(() => {
    if (!listo) return;
    setSinLeyenda(false);
    if (suelo) { setCargandoSuelo(true); setAviso(null); }
    web.current?.injectJavaScript(
      `window.setSuelo(${suelo ? JSON.stringify(prop) : 'null'}, ${JSON.stringify(prof)}); true;`);
  }, [listo, suelo, prop, prof]);

  const alMensaje = (e: WebViewMessageEvent) => {
    let m: { t?: string; capa?: string };
    try { m = JSON.parse(e.nativeEvent.data); } catch { return; }
    if (m.t === 'listo') setListo(true);
    else if (m.t === 'suelo_ok' || m.t === 'suelo_off') setCargandoSuelo(false);
    else if (m.t === 'wms_error') {
      setCargandoSuelo(false); setSuelo(false);
      setAviso('No se pudo cargar el mapa de suelo de SoilGrids (el servicio no responde o no hay internet). Se muestra el mapa normal; intenta de nuevo en unos minutos.');
    } else if (m.t === 'sin_leaflet') {
      setAviso('No se pudo cargar el mapa. Revisa tu conexion a internet.');
    }
  };

  const info = PROPIEDADES.find((p) => p.k === prop)!;
  return (
    <View style={{ flex: 1 }}>
      <View style={u.fila}>
        <Chip t="Mapa normal" on={!suelo} onPress={() => setSuelo(false)} />
        <Chip t="Mapa de suelo (calor)" on={suelo} onPress={() => { setAviso(null); setSuelo(true); }} />
      </View>
      {suelo && (
        <>
          <View style={u.fila}>
            {PROPIEDADES.map((p) => <Chip key={p.k} t={p.nombre} on={prop === p.k} onPress={() => setProp(p.k)} />)}
          </View>
          <View style={u.fila}>
            {PROFUNDIDADES.map((d) => <Chip key={d} t={d} on={prof === d} onPress={() => setProf(d)} />)}
          </View>
        </>
      )}
      {aviso && <Caja style={{ backgroundColor: '#fff8e1' }}><Text>{aviso}</Text></Caja>}

      <View style={{ flex: 1, minHeight: 320, borderRadius: 8, overflow: 'hidden', borderWidth: 1, borderColor: '#ddd' }}>
        {html && (
          <WebView ref={web} originWhitelist={['*']} javaScriptEnabled domStorageEnabled
            source={{ html, baseUrl: 'https://agrismart.app/' }}   // baseUrl: OpenStreetMap exige un Referer
            onMessage={alMensaje}
            onError={() => setAviso('No se pudo cargar el mapa. Revisa tu conexion a internet.')} />
        )}
        {suelo && !sinLeyenda && (
          <Image source={{ uri: urlLeyenda(prop, prof) }} onError={() => setSinLeyenda(true)}
            style={{ position: 'absolute', right: 8, bottom: 28, width: 22, height: 160, backgroundColor: '#ffffffaa' }} resizeMode="contain" />
        )}
        {suelo && cargandoSuelo && (
          <View style={{ position: 'absolute', left: 8, top: 8, backgroundColor: '#fffd', padding: 6, borderRadius: 6 }}>
            <Text style={u.chico}>Cargando capa de suelo...</Text>
          </View>
        )}
      </View>
      <Text style={u.chico}>
        {suelo
          ? `${info.nombre} (${prof}, media). Valores en ${info.unidad}. Datos globales de SoilGrids 250 m (ISRIC, CC BY 4.0): sirven como referencia, no reemplazan un analisis de suelo.`
          : 'Mapa base: OpenStreetMap. El recuadro verde es tu parcela.'}
      </Text>
    </View>
  );
}
