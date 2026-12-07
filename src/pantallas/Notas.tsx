// Notas de campo: se escriben y borran sin conexion (cola + sincronizacion con version).
import { useEffect, useState } from 'react';
import { FlatList, Pressable, ScrollView, Text, TextInput, View } from 'react-native';
import { db } from '../db';
import { borrarNota, guardarNota } from '../sync';
import { Boton, Chip, u } from '../ui';

type Nota = { id: string; celda_id: string | null; texto: string; version: number; pendiente: number };

export default function Notas({ celdaInicial, onUsada }: { celdaInicial: string | null; onUsada: () => void }) {
  const [notas, setNotas] = useState<Nota[]>([]);
  const [celdas, setCeldas] = useState<string[]>([]);
  const [texto, setTexto] = useState('');
  const [celda, setCelda] = useState<string | null>(null);

  useEffect(() => {
    if (celdaInicial) { setCelda(celdaInicial); onUsada(); }
  }, [celdaInicial, onUsada]);

  useEffect(() => {
    const cargar = async () => {
      setNotas(await db.getAllAsync<Nota>('SELECT id, celda_id, texto, version, pendiente FROM notas_campo WHERE borrado = 0 ORDER BY rowid DESC'));
      setCeldas((await db.getAllAsync<{ id: string }>('SELECT id FROM celdas ORDER BY id LIMIT 15')).map((c) => c.id));
    };
    void cargar();
    const t = setInterval(cargar, 1500);
    return () => clearInterval(t);
  }, []);

  const guardar = async () => {
    const t = texto.trim();
    if (!t) return;
    await guardarNota({ celda_id: celda, texto: t });
    setTexto('');
  };

  const opciones = celda && !celdas.includes(celda) ? [celda, ...celdas] : celdas;

  return (
    <View style={{ flex: 1 }}>
      <TextInput style={u.entrada} placeholder="Escribe una nota de campo" value={texto} onChangeText={setTexto} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0, marginBottom: 6 }}>
        <Chip t="sin celda" on={celda === null} onPress={() => setCelda(null)} />
        {opciones.map((c) => <Chip key={c} t={c} on={celda === c} onPress={() => setCelda(c)} />)}
      </ScrollView>
      <View style={u.fila}><Boton t="Guardar nota" onPress={guardar} /></View>
      <FlatList
        data={notas}
        keyExtractor={(n) => n.id}
        ListEmptyComponent={<Text style={{ marginTop: 16 }}>Sin notas todavia.</Text>}
        renderItem={({ item }) => (
          <View style={{ flexDirection: 'row', alignItems: 'center', borderBottomWidth: 1, borderBottomColor: '#eee', paddingVertical: 8 }}>
            <View style={{ flex: 1 }}>
              <Text>{item.texto}</Text>
              <Text style={u.chico}>
                {item.celda_id ? `celda ${item.celda_id} | ` : ''}v{item.version} {item.pendiente ? '| pendiente de enviar' : '| sincronizada'}
              </Text>
            </View>
            <Pressable onPress={() => void borrarNota(item.id)}><Text style={{ color: '#c62828', fontWeight: '600', paddingLeft: 12 }}>Borrar</Text></Pressable>
          </View>
        )}
      />
    </View>
  );
}
