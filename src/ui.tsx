import { ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View, ViewStyle } from 'react-native';

export const VERDE = '#2e7d32';

export function Chip({ t, on, onPress }: { t: string; on?: boolean; onPress: () => void }) {
  return (
    <Pressable style={[u.chip, on && u.chipOn]} onPress={onPress}>
      <Text style={on ? u.chipTxtOn : undefined}>{t}</Text>
    </Pressable>
  );
}

export function Boton({ t, onPress, gris, rojo, off }: { t: string; onPress: () => void; gris?: boolean; rojo?: boolean; off?: boolean }) {
  return (
    <Pressable
      disabled={off}
      style={[u.boton, gris && { backgroundColor: '#607d8b' }, rojo && { backgroundColor: '#c62828' }, off && { opacity: 0.4 }]}
      onPress={onPress}>
      <Text style={u.botonTxt}>{t}</Text>
    </Pressable>
  );
}

export function Caja({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[u.caja, style]}>{children}</View>;
}

export function Paso({ etiqueta, valor, menos, mas }: { etiqueta: string; valor: string; menos: () => void; mas: () => void }) {
  return (
    <View style={u.paso}>
      <Text style={{ flex: 1 }}>{etiqueta}</Text>
      <Pressable style={u.pasoBtn} onPress={menos}><Text style={u.pasoTxt}>-</Text></Pressable>
      <Text style={u.pasoVal}>{valor}</Text>
      <Pressable style={u.pasoBtn} onPress={mas}><Text style={u.pasoTxt}>+</Text></Pressable>
    </View>
  );
}

export const u = StyleSheet.create({
  chip: { borderWidth: 1, borderColor: '#bbb', borderRadius: 16, paddingHorizontal: 10, paddingVertical: 4, marginRight: 6, marginBottom: 6 },
  chipOn: { backgroundColor: '#cfe8cf', borderColor: '#5a9a5a' },
  chipTxtOn: { fontWeight: '600' },
  boton: { backgroundColor: VERDE, borderRadius: 8, paddingVertical: 10, paddingHorizontal: 14, marginRight: 8, marginBottom: 6 },
  botonTxt: { color: '#fff', fontWeight: '600' },
  caja: { backgroundColor: '#f2f2f2', borderRadius: 8, padding: 10, marginBottom: 8 },
  negrita: { fontWeight: '600' },
  chico: { fontSize: 12, color: '#666' },
  fila: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center' },
  h2: { fontSize: 16, fontWeight: '700', marginBottom: 6 },
  paso: { flexDirection: 'row', alignItems: 'center', marginBottom: 6 },
  pasoBtn: { width: 36, height: 36, borderRadius: 18, backgroundColor: '#e0e0e0', alignItems: 'center', justifyContent: 'center' },
  pasoTxt: { fontSize: 20, fontWeight: '700' },
  pasoVal: { width: 64, textAlign: 'center', fontWeight: '600' },
  entrada: { borderWidth: 1, borderColor: '#bbb', borderRadius: 8, padding: 10, marginBottom: 8 },
});
