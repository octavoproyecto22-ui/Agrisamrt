// Lecturas de los nodos (reales o simulados) de las ultimas 48 h guardadas en el telefono.
import { useEffect, useMemo, useState } from 'react';
import { Pressable, ScrollView, Text, View } from 'react-native';
import { db } from '../db';
import { ciclo } from '../sync';
import { Caja, Chip, u } from '../ui';
import { fmt, parseTs } from '../util';

type Fila = {
  medido_en: string; humedad_suelo: number | null; temperatura_suelo: number | null;
  temperatura_aire: number | null; humedad_aire: number | null; ph: number | null; bateria_v: number | null;
};
type Nodo = { nodo_id: string; c: number; ult: string };
const VARIABLES = [
  { k: 'humedad_suelo', n: 'Humedad suelo', un: '%' },
  { k: 'temperatura_suelo', n: 'Temp. suelo', un: 'C' },
  { k: 'ph', n: 'pH suelo', un: 'pH' },
  { k: 'temperatura_aire', n: 'Temp. aire', un: 'C' },
  { k: 'humedad_aire', n: 'Humedad aire', un: '%' },
  { k: 'bateria_v', n: 'Bateria', un: 'V' },
] as const;
type Var = (typeof VARIABLES)[number]['k'];
const VENTANAS = [6, 24, 48];
const BARRAS = 48;
const BATERIA_BAJA = 3.5;

export default function Sensores() {
  const [nodos, setNodos] = useState<Nodo[]>([]);
  const [nodo, setNodo] = useState<string | null>(null);
  const [filas, setFilas] = useState<Fila[]>([]);
  const [variable, setVariable] = useState<Var>('humedad_suelo');
  const [horas, setHoras] = useState(24);
  const [ultimos, setUltimos] = useState<Record<string, Fila>>({});

  useEffect(() => {
    const cargar = async () => {
      const n = await db.getAllAsync<Nodo>(
        "SELECT nodo_id, count(*) AS c, max(medido_en) AS ult FROM lecturas GROUP BY nodo_id ORDER BY CASE WHEN nodo_id LIKE 'esp32%' THEN 0 ELSE 1 END, nodo_id"
      );
      setNodos(n);
      const ult: Record<string, Fila> = {};
      for (const x of n) {
        const f = await db.getFirstAsync<Fila>(
          'SELECT medido_en, humedad_suelo, temperatura_suelo, temperatura_aire, humedad_aire, ph, bateria_v FROM lecturas WHERE nodo_id = ? ORDER BY medido_en DESC LIMIT 1', x.nodo_id);
        if (f) ult[x.nodo_id] = f;
      }
      setUltimos(ult);
      setNodo((actual) => actual ?? n[0]?.nodo_id ?? null);
    };
    void cargar();
    void ciclo();
    const t = setInterval(() => { void cargar(); }, 5000);
    const tSync = setInterval(() => { void ciclo(); }, 10000);
    return () => { clearInterval(t); clearInterval(tSync); };
  }, []);

  useEffect(() => {
    if (!nodo) return;
    let vivo = true;
    const cargar = async () => {
      const f = await db.getAllAsync<Fila>(
        'SELECT medido_en, humedad_suelo, temperatura_suelo, temperatura_aire, humedad_aire, ph, bateria_v FROM lecturas WHERE nodo_id = ? ORDER BY medido_en', nodo);
      if (vivo) setFilas(f);
    };
    void cargar();
    const t = setInterval(cargar, 5000);
    return () => { vivo = false; clearInterval(t); };
  }, [nodo]);

  // Promedio por intervalo: la ventana termina en la ultima lectura (asi se ve aunque no haya conexion).
  const serie = useMemo(() => {
    const pts = filas.map((f) => ({ t: parseTs(f.medido_en), v: f[variable] })).filter((p) => !Number.isNaN(p.t));
    if (!pts.length) return null;
    const fin = Math.max(...pts.map((p) => p.t));
    const ini = fin - horas * 3600_000;
    const paso = (fin - ini) / BARRAS;
    const suma = new Array<number>(BARRAS).fill(0);
    const cuenta = new Array<number>(BARRAS).fill(0);
    const vals: number[] = [];
    for (const p of pts) {
      if (p.t < ini || p.v == null) continue;
      const i = Math.min(BARRAS - 1, Math.floor((p.t - ini) / paso));
      suma[i] += p.v; cuenta[i] += 1; vals.push(p.v);
    }
    if (!vals.length) return null;
    const barras = suma.map((s, i) => (cuenta[i] ? s / cuenta[i] : null));
    const prom = vals.reduce((a, b) => a + b, 0) / vals.length;
    return { barras, ini, fin, min: Math.min(...vals), max: Math.max(...vals), prom, n: vals.length, ultimo: vals[vals.length - 1] };
  }, [filas, variable, horas]);

  const info = VARIABLES.find((x) => x.k === variable)!;

  if (!nodos.length) {
    return (
      <Caja>
        <Text style={u.negrita}>Aun no hay lecturas en el telefono.</Text>
        <Text>Se descargan al conectarte al servidor (ventana de 48 h). Si ya estas conectado, espera un minuto.</Text>
      </Caja>
    );
  }

  const lo = serie ? serie.min - (serie.max - serie.min || 1) * 0.15 : 0;
  const hi = serie ? serie.max : 1;
  const hora = (ms: number) => new Date(ms).toLocaleString([], { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });

  return (
    <ScrollView>
      <Text style={u.h2}>Nodos ({nodos.length})</Text>
      {nodos.map((n) => {
        const l = ultimos[n.nodo_id];
        const baja = l?.bateria_v != null && l.bateria_v < BATERIA_BAJA;
        return (
          <Pressable key={n.nodo_id} onPress={() => setNodo(n.nodo_id)}
            style={[u.caja, nodo === n.nodo_id && { backgroundColor: '#cfe8cf' }]}>
            <Text style={u.negrita}>{n.nodo_id.length > 8 ? n.nodo_id.slice(-6) : n.nodo_id}  <Text style={u.chico}>({n.c} lecturas)</Text></Text>
            <Text style={u.chico}>
              suelo {fmt(l?.humedad_suelo, 1)} % | {fmt(l?.temperatura_suelo, 1)} C | pH {fmt(l?.ph, 2)} | aire {fmt(l?.temperatura_aire, 1)} C ({fmt(l?.humedad_aire, 0)} %)
              {baja ? '  BATERIA BAJA' : ''}
            </Text>
          </Pressable>
        );
      })}

      <View style={u.fila}>
        {VARIABLES.map((x) => <Chip key={x.k} t={x.n} on={variable === x.k} onPress={() => setVariable(x.k)} />)}
      </View>
      <View style={u.fila}>
        {VENTANAS.map((h) => <Chip key={h} t={`${h} h`} on={horas === h} onPress={() => setHoras(h)} />)}
      </View>

      <Caja>
        <Text style={u.negrita}>{info.n} - nodo {nodo && nodo.length > 8 ? nodo.slice(-6) : nodo}</Text>
        {serie ? (
          <>
            <View style={{ flexDirection: 'row', alignItems: 'flex-end', height: 120, marginVertical: 8 }}>
              {serie.barras.map((v, i) => (
                <View key={i} style={{
                  flex: 1, marginHorizontal: 0.5, borderRadius: 1,
                  height: v == null ? 0 : Math.max(2, ((v - lo) / (hi - lo || 1)) * 120),
                  backgroundColor: '#2e7d32',
                }} />
              ))}
            </View>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
              <Text style={u.chico}>{hora(serie.ini)}</Text><Text style={u.chico}>{hora(serie.fin)}</Text>
            </View>
            <Text style={{ marginTop: 6 }}>
              Ultimo {fmt(serie.ultimo)} {info.un} | min {fmt(serie.min)} | prom {fmt(serie.prom)} | max {fmt(serie.max)}
            </Text>
            <Text style={u.chico}>{serie.n} lecturas en la ventana. Cada barra es el promedio de {fmt((horas * 60) / BARRAS, 0)} min.</Text>
          </>
        ) : (
          <Text>Sin datos de esta variable en la ventana.</Text>
        )}
      </Caja>
    </ScrollView>
  );
}
