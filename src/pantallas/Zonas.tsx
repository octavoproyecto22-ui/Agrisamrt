// Zonas de manejo: se pide el calculo al servidor (k-means, con o sin restriccion de tamano).
// Sin conexion la solicitud queda en el telefono y se envia sola al volver la red.
import { useEffect, useState } from 'react';
import { ScrollView, Text, View } from 'react-native';
import { db } from '../db';
import { ciclo } from '../sync';
import { ParamsZonas, Solicitud, borrarSolicitud, listarSolicitudes, solicitarZonas } from '../zonas';
import { Boton, Caja, Chip, Paso, u } from '../ui';
import { fmt } from '../util';

const VARS = [
  ['ph', 'pH'], ['nitrogeno', 'Nitrogeno'], ['carbono_organico', 'C organico'], ['arcilla', 'Arcilla'],
  ['arena', 'Arena'], ['limo', 'Limo'], ['fosforo', 'Fosforo'], ['potasio', 'Potasio'],
] as const;
const PESOS = [0, 0.5, 1, 2];

export default function Zonas({ onVer }: { onVer: (s: Solicitud) => void }) {
  const [k, setK] = useState(5);
  const [holgura, setHolgura] = useState(15);
  const [metodo, setMetodo] = useState<ParamsZonas['metodo']>('kmeans_tamano');
  const [peso, setPeso] = useState(0.5);
  const [vars, setVars] = useState<string[]>(['ph', 'nitrogeno', 'carbono_organico', 'arcilla', 'arena']);
  const [lista, setLista] = useState<Solicitud[]>([]);
  const [nCeldas, setNCeldas] = useState(0);

  useEffect(() => {
    const cargar = async () => {
      setLista(await listarSolicitudes());
      setNCeldas((await db.getFirstAsync<{ c: number }>('SELECT count(*) AS c FROM celdas'))?.c ?? 0);
    };
    void cargar();
    const t = setInterval(cargar, 1500);
    return () => clearInterval(t);
  }, []);

  const alternar = (v: string) => setVars((a) => (a.includes(v) ? a.filter((x) => x !== v) : [...a, v]));
  const medio = nCeldas ? nCeldas / k : 0;
  const puede = vars.length > 0 && nCeldas >= k;

  const pedir = async () => {
    await solicitarZonas({ k, metodo, holgura: holgura / 100, peso_espacial: peso, variables: vars, semilla: 42 });
    setLista(await listarSolicitudes());
    void ciclo();
  };

  return (
    <ScrollView>
      <Caja>
        <Text style={u.h2}>Nueva solicitud</Text>
        <Paso etiqueta="Numero de zonas (k)" valor={String(k)} menos={() => setK((x) => Math.max(2, x - 1))} mas={() => setK((x) => Math.min(12, x + 1))} />
        <View style={u.fila}>
          <Chip t="k-means con tamano" on={metodo === 'kmeans_tamano'} onPress={() => setMetodo('kmeans_tamano')} />
          <Chip t="k-means simple" on={metodo === 'kmeans'} onPress={() => setMetodo('kmeans')} />
        </View>
        {metodo === 'kmeans_tamano' && (
          <>
            <Paso etiqueta="Holgura de tamano (+-%)" valor={`${holgura} %`} menos={() => setHolgura((x) => Math.max(5, x - 5))} mas={() => setHolgura((x) => Math.min(40, x + 5))} />
            {medio > 0 && (
              <Text style={u.chico}>
                Cada zona tendra entre {Math.max(1, Math.floor(medio * (1 - holgura / 100)))} y {Math.ceil(medio * (1 + holgura / 100))} celdas.
              </Text>
            )}
          </>
        )}
        <Text style={[u.negrita, { marginTop: 8 }]}>Peso de la cercania espacial</Text>
        <View style={u.fila}>
          {PESOS.map((p) => <Chip key={p} t={String(p)} on={peso === p} onPress={() => setPeso(p)} />)}
        </View>
        <Text style={u.chico}>0 ignora la ubicacion (zonas dispersas); mas alto junta celdas vecinas.</Text>
        <Text style={[u.negrita, { marginTop: 8 }]}>Variables de suelo</Text>
        <View style={u.fila}>
          {VARS.map(([v, n]) => <Chip key={v} t={n} on={vars.includes(v)} onPress={() => alternar(v)} />)}
        </View>
        <Boton t="Solicitar zonas" onPress={pedir} off={!puede} />
        {!puede && <Text style={u.chico}>{nCeldas < k ? `Hay ${nCeldas} celdas en el telefono; hacen falta al menos ${k}.` : 'Elige al menos una variable.'}</Text>}
      </Caja>

      <Text style={u.h2}>Solicitudes</Text>
      {lista.length === 0 && <Text style={u.chico}>Todavia no hay solicitudes.</Text>}
      {lista.map((s) => {
        const m = s.respuesta?.metricas;
        return (
          <Caja key={s.id} style={{ backgroundColor: s.estado === 'error' ? '#fdecea' : s.estado === 'listo' ? '#e6f4ea' : '#fff8e1' }}>
            <Text style={u.negrita}>
              k={s.params.k} | {s.params.metodo === 'kmeans' ? 'k-means' : `con tamano +-${Math.round(s.params.holgura * 100)} %`} | peso {s.params.peso_espacial}
            </Text>
            <Text style={u.chico}>{new Date(s.creado_en).toLocaleString()} | {s.params.variables.length} variables</Text>
            {s.estado === 'pendiente' && <Text>En cola: se enviara al servidor cuando haya conexion.</Text>}
            {s.estado === 'error' && <Text>No se pudo calcular: {s.error}</Text>}
            {s.estado === 'listo' && s.respuesta && (
              <>
                <Text>
                  Calculado en {s.respuesta.arquitectura} ({fmt(s.respuesta.tiempo_total_ms, 0)} ms) | silueta {fmt(m?.silueta)}
                  {m?.cumplimiento_tamanos != null ? ` | tamanos cumplidos ${fmt(m.cumplimiento_tamanos * 100, 0)} %` : ''}
                </Text>
                {m?.tamanos && <Text style={u.chico}>Celdas por zona: {m.tamanos.join(', ')}</Text>}
              </>
            )}
            <View style={[u.fila, { marginTop: 6 }]}>
              {s.estado === 'listo' && <Boton t="Ver en el mapa" onPress={() => onVer(s)} />}
              <Boton t="Borrar" rojo onPress={() => borrarSolicitud(s.id).then(async () => setLista(await listarSolicitudes()))} />
            </View>
          </Caja>
        );
      })}
    </ScrollView>
  );
}
