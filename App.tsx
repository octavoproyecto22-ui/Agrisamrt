import { useCallback, useEffect, useState } from 'react';
import { AppState, Pressable, StyleSheet, Text, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import NetInfo from '@react-native-community/netinfo';
import { db } from './src/db';
import { ciclo, Estado, suscribir } from './src/sync';
import { Solicitud } from './src/zonas';
import Parcela from './src/pantallas/Parcela';
import Sensores from './src/pantallas/Sensores';
import ZonasHub from './src/pantallas/ZonasHub';
import Acceso from './src/pantallas/Acceso';
import Admin from './src/pantallas/Admin';
import { refrescarSesion, salir, useSesion } from './src/sesion';
import Notas from './src/pantallas/Notas';

type Pestana = 'parcela' | 'sensores' | 'zonas' | 'notas' | 'admin';
const PESTANAS: [Pestana, string][] = [['parcela', 'Parcela'], ['sensores', 'Sensores'], ['zonas', 'Zonas'], ['notas', 'Notas']];

export default function App() {
  const yo = useSesion();                                          // usuario con sesion iniciada (null = pantalla de acceso)
  const [estado, setEstado] = useState<Estado | null>(null);
  const [enCola, setEnCola] = useState(0);
  const [conflictos, setConflictos] = useState(0);
  const [pestana, setPestana] = useState<Pestana>('parcela');
  const [zona, setZona] = useState<Solicitud | null>(null);
  const [celdaNota, setCeldaNota] = useState<string | null>(null);

  const contar = useCallback(async () => {
    const pend = (await db.getFirstAsync<{ c: number }>("SELECT count(*) AS c FROM outbox WHERE estado = 'pendiente'"))?.c ?? 0;
    const zon = (await db.getFirstAsync<{ c: number }>("SELECT count(*) AS c FROM zonas_solicitudes WHERE estado = 'pendiente'"))?.c ?? 0;
    setEnCola(pend + zon);
    setConflictos((await db.getFirstAsync<{ c: number }>("SELECT count(*) AS c FROM outbox WHERE estado <> 'pendiente'"))?.c ?? 0);
  }, []);

  useEffect(() => {
    const quitar = suscribir(setEstado);
    void ciclo();                                                   // al abrir la app
    void refrescarSesion();                                         // confirma el rol con el servidor (sin red: sigue la sesion guardada)
    const reloj = setInterval(contar, 1500);
    void contar();
    const app = AppState.addEventListener('change', (s) => { if (s === 'active') void ciclo(); });   // volver a primer plano
    const red = NetInfo.addEventListener((s) => { if (s.isConnected) void ciclo(); });               // recuperar red
    return () => { quitar(); clearInterval(reloj); app.remove(); red(); };
  }, [contar]);

  const conectado = !!estado?.base;
  const pestanas: [Pestana, string][] = yo?.rol === 'administrador' ? [...PESTANAS, ['admin', 'Admin']] : PESTANAS;
  const quitarCelda = useCallback(() => setCeldaNota(null), []);
  if (!yo) return <Acceso />;                                      // sin sesion: solo la pantalla de acceso (despues de todos los hooks)

  return (
    <View style={s.pantalla}>
      <StatusBar style="dark" />
      <View style={s.cabecera}>
        <View style={s.filaTitulo}>
          <Text style={s.titulo}>AgriSmart</Text>
          <Pressable onPress={salir}><Text style={s.chico}>{yo.usuario} ({yo.rol})  -  Salir</Text></Pressable>
        </View>
        <View style={[s.estado, { backgroundColor: conectado ? '#e6f4ea' : '#fdecea' }]}>
          <Text style={s.negrita}>{conectado ? `Conectado a ${estado?.servidor ?? '...'}` : 'Sin conexion: modo offline'}</Text>
          <Text style={s.chico}>
            En cola: {enCola}{conflictos ? `  |  conflictos/errores: ${conflictos}` : ''}  |{' '}
            {estado?.sincronizando ? 'sincronizando...' : estado?.ultimaSync ? `sync ${new Date(estado.ultimaSync).toLocaleTimeString()}` : 'sin sincronizar'}
            {estado?.error ? ` (${estado.error})` : ''}
          </Text>
        </View>
      </View>

      <View style={s.cuerpo}>
        {pestana === 'parcela' && (
          <Parcela zona={zona} onQuitarZona={() => setZona(null)}
            onNota={(id) => { setCeldaNota(id); setPestana('notas'); }} />
        )}
        {pestana === 'sensores' && <Sensores />}
        {pestana === 'zonas' && <ZonasHub onVer={(sol) => { setZona(sol); setPestana('parcela'); }} />}
        {pestana === 'notas' && <Notas celdaInicial={celdaNota} onUsada={quitarCelda} />}
        {pestana === 'admin' && yo.rol === 'administrador' && <Admin />}
      </View>

      <View style={s.barra}>
        {pestanas.map(([id, nombre]) => (
          <Pressable key={id} style={[s.tab, pestana === id && s.tabOn]} onPress={() => setPestana(id)}>
            <Text style={pestana === id ? s.tabTxtOn : s.tabTxt}>{nombre}</Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  pantalla: { flex: 1, backgroundColor: '#fff' },
  cabecera: { paddingTop: 48, paddingHorizontal: 16 },
  filaTitulo: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 },
  titulo: { fontSize: 22, fontWeight: '700' },
  estado: { borderRadius: 8, padding: 8, marginBottom: 6 },
  negrita: { fontWeight: '600' },
  chico: { fontSize: 12, color: '#444' },
  cuerpo: { flex: 1, paddingHorizontal: 16 },
  barra: { flexDirection: 'row', borderTopWidth: 1, borderTopColor: '#ddd', paddingBottom: 16, backgroundColor: '#fafafa' },
  tab: { flex: 1, alignItems: 'center', paddingVertical: 12 },
  tabOn: { borderTopWidth: 3, borderTopColor: '#2e7d32', marginTop: -1 },
  tabTxt: { color: '#555' },
  tabTxtOn: { color: '#2e7d32', fontWeight: '700' },
});
