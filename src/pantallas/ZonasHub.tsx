// Pestana "Zonas": dos vistas. "Calcular zonas" es la pantalla de siempre (Zonas.tsx, sin cambios);
// "Mapa" es el mapa de la parcela con el interruptor normal <-> suelo.
import { useState } from 'react';
import { View } from 'react-native';
import { Solicitud } from '../zonas';
import { Chip, u } from '../ui';
import Zonas from './Zonas';
import MapaZonas from './MapaZonas';

export default function ZonasHub({ onVer }: { onVer: (s: Solicitud) => void }) {
  const [vista, setVista] = useState<'calcular' | 'mapa'>('calcular');
  return (
    <View style={{ flex: 1 }}>
      <View style={u.fila}>
        <Chip t="Calcular zonas" on={vista === 'calcular'} onPress={() => setVista('calcular')} />
        <Chip t="Mapa" on={vista === 'mapa'} onPress={() => setVista('mapa')} />
      </View>
      {vista === 'calcular' ? <Zonas onVer={onVer} /> : <MapaZonas />}
    </View>
  );
}
