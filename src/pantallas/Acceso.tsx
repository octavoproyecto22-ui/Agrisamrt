// Pantalla de acceso: iniciar sesion o crear cuenta de agricultor (solo usuario y contrasena).
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, Text, TextInput, View } from 'react-native';
import { entrar, registrar } from '../sesion';
import { Boton, Caja, Chip, u } from '../ui';

export default function Acceso() {
  const [crear, setCrear] = useState(false);
  const [usuario, setUsuario] = useState('');
  const [clave, setClave] = useState('');
  const [clave2, setClave2] = useState('');
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const enviar = async () => {
    setError(null);
    const nombre = usuario.trim();
    if (!nombre || !clave) return setError('Escribe tu usuario y tu contrasena.');
    if (crear) {
      if (clave.length < 4) return setError('La contrasena debe tener al menos 4 caracteres.');
      if (clave !== clave2) return setError('Las contrasenas no coinciden.');
    }
    setOcupado(true);
    try {
      await (crear ? registrar(nombre, clave) : entrar(nombre, clave));   // al terminar, App muestra la app sola
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo completar la operacion.');
    } finally {
      setOcupado(false);
    }
  };

  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: '#fff' }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={{ padding: 20, paddingTop: 72 }} keyboardShouldPersistTaps="handled">
        <Text style={{ fontSize: 28, fontWeight: '700', marginBottom: 4 }}>AgriSmart</Text>
        <Text style={[u.chico, { marginBottom: 16 }]}>{crear ? 'Crea tu cuenta de agricultor' : 'Inicia sesion para continuar'}</Text>
        <View style={u.fila}>
          <Chip t="Iniciar sesion" on={!crear} onPress={() => { setCrear(false); setError(null); }} />
          <Chip t="Crear cuenta" on={crear} onPress={() => { setCrear(true); setError(null); }} />
        </View>
        <Caja>
          <Text style={u.negrita}>Usuario</Text>
          <TextInput style={u.entrada} value={usuario} onChangeText={setUsuario} autoCapitalize="none" autoCorrect={false}
            placeholder="usuario" textContentType="username" />
          <Text style={u.negrita}>Contrasena</Text>
          <TextInput style={u.entrada} value={clave} onChangeText={setClave} secureTextEntry autoCapitalize="none"
            placeholder="minimo 4 caracteres" textContentType={crear ? 'newPassword' : 'password'} />
          {crear && (
            <>
              <Text style={u.negrita}>Repite la contrasena</Text>
              <TextInput style={u.entrada} value={clave2} onChangeText={setClave2} secureTextEntry autoCapitalize="none" />
              <Text style={u.chico}>Tu cuenta queda activa al instante con el rol de agricultor.</Text>
            </>
          )}
          {error && <Text style={{ color: '#c62828', marginVertical: 6 }}>{error}</Text>}
          <Boton t={ocupado ? 'Un momento...' : crear ? 'Crear cuenta' : 'Entrar'} onPress={enviar} off={ocupado} />
        </Caja>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
