// Mapa de la parcela: una celda de SoilGrids (~250 m) = un cuadro, coloreado por la variable elegida
// o por zona de manejo. Todo sale de la base local: funciona sin conexion.
import { useEffect, useMemo, useState } from 'react';
import { Pressable, ScrollView, Text, useWindowDimensions, View } from 'react-native';
import { db } from '../db';
import { refrescarCeldas } from '../sync';
import { Solicitud } from '../zonas';
import { Boton, Caja, Chip, u } from '../ui';
import { Celda, VARS_SUELO, VarSuelo, colorEscala, colorZona, fmt } from '../util';

type Props = { zona: Solicitud | null; onQuitarZona: () => void; onNota: (celdaId: string) => void };

export default function Parcela({ zona, onQuitarZona, onNota }: Props) {
  const { width } = useWindowDimensions();
  const [celdas, setCeldas] = useState<Celda[]>([]);
  const [variable, setVariable] = useState<VarSuelo>('ph');
  const [sel, setSel] = useState<string | null>(null);

  // Recarga solo si cambio algo (cantidad o suma de pH), para no redibujar 500 cuadros cada vez.
  useEffect(() => {
    let firma = '';
    const cargar = async () => {
      const f = await db.getFirstAsync<{ c: number; s: number | null }>('SELECT count(*) AS c, sum(ph + nitrogeno + fosforo) AS s FROM celdas');
      const nueva = `${f?.c}|${f?.s}`;
      if (nueva === firma) return;
      firma = nueva;
      setCeldas(await db.getAllAsync<Celda>('SELECT * FROM celdas ORDER BY id'));
    };
    void cargar();
    const t = setInterval(cargar, 4000);
    return () => clearInterval(t);
  }, []);

  const modoZonas = !!(zona && zona.respuesta);
  const zonaDe = useMemo(() => {
    const m = new Map<string, number>();
    zona?.respuesta?.asignaciones.forEach((a) => m.set(a.id, a.zona));
    return m;
  }, [zona]);

  const geo = useMemo(() => {
    if (!celdas.length) return null;
    const lons = [...new Set(celdas.map((c) => c.lon))].sort((a, b) => a - b);
    let paso = 0.00225;
    let min = Infinity;
    for (let i = 1; i < lons.length; i++) { const d = lons[i] - lons[i - 1]; if (d > 1e-7 && d < min) min = d; }
    if (min < Infinity) paso = min;
    const minLon = lons[0];
    const maxLat = Math.max(...celdas.map((c) => c.lat));
    const minLat = Math.min(...celdas.map((c) => c.lat));
    const ncols = Math.round((lons[lons.length - 1] - minLon) / paso) + 1;
    const nrows = Math.round((maxLat - minLat) / paso) + 1;
    return { paso, minLon, maxLat, ncols, nrows };
  }, [celdas]);

  const rango = useMemo(() => {
    const v = celdas.map((c) => c[variable]).filter((x): x is number => x != null);
    return v.length ? { min: Math.min(...v), max: Math.max(...v) } : { min: 0, max: 1 };
  }, [celdas, variable]);

  const info = VARS_SUELO.find((x) => x.k === variable)!;
  const celdaSel = celdas.find((c) => c.id === sel) ?? null;

  if (!geo) {
    return (
      <Caja>
        <Text style={u.negrita}>Aun no hay celdas en el telefono.</Text>
        <Text>Conectate una vez al servidor de la red local; se descargan solas (o pulsa Refrescar).</Text>
        <View style={{ marginTop: 8 }}><Boton t="Refrescar celdas" onPress={refrescarCeldas} gris /></View>
      </Caja>
    );
  }

  const ancho = width - 32;
  const lado = Math.max(4, Math.floor(ancho / geo.ncols));
  const colorCelda = (c: Celda) => {
    if (modoZonas) { const z = zonaDe.get(c.id); return z == null ? '#ddd' : colorZona(z); }
    const v = c[variable];
    return v == null ? '#ddd' : colorEscala((v - rango.min) / (rango.max - rango.min || 1));
  };

  const tamanos = zona?.respuesta?.metricas.tamanos;

  return (
    <ScrollView>
      <Text style={u.h2}>Parcela: {celdas.length} celdas de ~250 m</Text>
      <View style={u.fila}>
        {zona?.respuesta && <Chip t={`Zonas (k=${zona.params.k})`} on={modoZonas} onPress={() => { /* ya activo */ }} />}
        {VARS_SUELO.map((x) => (
          <Chip key={x.k} t={x.nombre} on={!modoZonas && variable === x.k}
            onPress={() => { if (modoZonas) onQuitarZona(); setVariable(x.k); }} />
        ))}
      </View>

      <View style={{ width: geo.ncols * lado, height: geo.nrows * lado, backgroundColor: '#eee', alignSelf: 'center', marginBottom: 8 }}>
        {celdas.map((c) => (
          <Pressable key={c.id} onPress={() => setSel(c.id)}
            style={{
              position: 'absolute', backgroundColor: colorCelda(c),
              left: Math.round((c.lon - geo.minLon) / geo.paso) * lado,
              top: Math.round((geo.maxLat - c.lat) / geo.paso) * lado,
              width: lado - 1, height: lado - 1,
              borderWidth: sel === c.id ? 2 : 0, borderColor: '#000',
            }} />
        ))}
      </View>

      {modoZonas ? (
        <Caja>
          <Text style={u.negrita}>Zonas de manejo ({zona!.respuesta!.metodo})</Text>
          <View style={u.fila}>
            {(tamanos ?? []).map((n, i) => (
              <View key={i} style={{ flexDirection: 'row', alignItems: 'center', marginRight: 10 }}>
                <View style={{ width: 12, height: 12, backgroundColor: colorZona(i), marginRight: 4 }} />
                <Text style={u.chico}>Z{i + 1}: {n}</Text>
              </View>
            ))}
          </View>
        </Caja>
      ) : (
        <Caja>
          <Text style={u.negrita}>{info.nombre} {info.unidad ? `(${info.unidad})` : ''}</Text>
          <View style={{ flexDirection: 'row', height: 10, marginVertical: 4 }}>
            {Array.from({ length: 12 }, (_, i) => <View key={i} style={{ flex: 1, backgroundColor: colorEscala(i / 11) }} />)}
          </View>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
            <Text style={u.chico}>{fmt(rango.min)}</Text><Text style={u.chico}>{fmt(rango.max)}</Text>
          </View>
        </Caja>
      )}

      {celdaSel ? (
        <Caja>
          <Text style={u.negrita}>Celda {celdaSel.id}{zonaDe.has(celdaSel.id) ? `  |  zona ${zonaDe.get(celdaSel.id)! + 1}` : ''}</Text>
          <Text style={u.chico}>{celdaSel.lat.toFixed(5)}, {celdaSel.lon.toFixed(5)}</Text>
          {VARS_SUELO.map((x) => (
            <Text key={x.k}>{x.nombre}: {fmt(celdaSel[x.k])} {x.unidad}</Text>
          ))}
          <View style={{ marginTop: 8 }}><Boton t="Nota en esta celda" onPress={() => onNota(celdaSel.id)} /></View>
        </Caja>
      ) : (
        <Text style={u.chico}>Toca una celda para ver su suelo.</Text>
      )}
      <Text style={[u.chico, { marginVertical: 8 }]}>
        Suelo: SoilGrids 2.0 (Poggio et al., 2021), capa 0-30 cm. Fosforo y potasio son sinteticos (SoilGrids no los trae).
      </Text>
      <Boton t="Refrescar celdas" onPress={refrescarCeldas} gris />
    </ScrollView>
  );
}
