// Panel del administrador: ver, crear, editar (nombre, contrasena, rol, activo) y borrar usuarios.
// Visible solo con rol 'administrador'; el servidor vuelve a comprobar el rol en cada llamada.
import { useCallback, useEffect, useState } from 'react';
import { Alert, ScrollView, Text, TextInput, View } from 'react-native';
import { ErrorApi, Rol, Usuario, borrarUsuario, crearUsuario, editarUsuario, listarUsuarios, useSesion } from '../sesion';
import { Boton, Caja, Chip, u } from '../ui';

const ROLES: [Rol, string][] = [['agricultor', 'Agricultor'], ['administrador', 'Administrador']];

export default function Admin() {
  const yo = useSesion();
  const [lista, setLista] = useState<Usuario[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  // formulario de alta
  const [nUsuario, setNUsuario] = useState('');
  const [nClave, setNClave] = useState('');
  const [nRol, setNRol] = useState<Rol>('agricultor');
  // edicion en linea
  const [editando, setEditando] = useState<string | null>(null);
  const [eUsuario, setEUsuario] = useState('');
  const [eClave, setEClave] = useState('');

  const cargar = useCallback(async () => {
    setCargando(true);
    try { setLista(await listarUsuarios()); setError(null); }
    catch (e) { setError(e instanceof ErrorApi ? e.message : 'No se pudo cargar la lista.'); }
    finally { setCargando(false); }
  }, []);
  useEffect(() => { void cargar(); }, [cargar]);

  // Ejecuta una accion y refresca la lista; los errores del servidor se muestran tal cual.
  const hacer = async (f: () => Promise<unknown>) => {
    try { await f(); setError(null); await cargar(); return true; }
    catch (e) { setError(e instanceof ErrorApi ? e.message : 'No se pudo completar la operacion.'); return false; }
  };

  const crear = async () => {
    if (await hacer(() => crearUsuario(nUsuario.trim(), nClave, nRol))) { setNUsuario(''); setNClave(''); setNRol('agricultor'); }
  };
  const abrirEdicion = (x: Usuario) => { setEditando(editando === x.id ? null : x.id); setEUsuario(x.usuario); setEClave(''); };
  const guardar = async (x: Usuario) => {
    const cambios: { usuario?: string; clave?: string } = {};
    if (eUsuario.trim() && eUsuario.trim().toLowerCase() !== x.usuario) cambios.usuario = eUsuario.trim();
    if (eClave) cambios.clave = eClave;
    if (!Object.keys(cambios).length) { setEditando(null); return; }
    if (await hacer(() => editarUsuario(x.id, cambios))) setEditando(null);
  };
  const confirmarBorrado = (x: Usuario) =>
    Alert.alert('Borrar usuario', `Se borrara "${x.usuario}" y no se puede deshacer.`, [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Borrar', style: 'destructive', onPress: () => void hacer(() => borrarUsuario(x.id)) },
    ]);

  return (
    <ScrollView keyboardShouldPersistTaps="handled">
      <Caja>
        <Text style={u.h2}>Nuevo usuario</Text>
        <TextInput style={u.entrada} value={nUsuario} onChangeText={setNUsuario} placeholder="usuario" autoCapitalize="none" autoCorrect={false} />
        <TextInput style={u.entrada} value={nClave} onChangeText={setNClave} placeholder="contrasena (minimo 4)" secureTextEntry autoCapitalize="none" />
        <View style={u.fila}>
          {ROLES.map(([r, n]) => <Chip key={r} t={n} on={nRol === r} onPress={() => setNRol(r)} />)}
        </View>
        <Boton t="Crear usuario" onPress={crear} off={!nUsuario.trim() || !nClave} />
      </Caja>

      {error && <Text style={{ color: '#c62828', marginBottom: 8 }}>{error}</Text>}
      <View style={[u.fila, { justifyContent: 'space-between' }]}>
        <Text style={u.h2}>Usuarios ({lista.length})</Text>
        <Boton t={cargando ? 'Cargando...' : 'Actualizar'} gris onPress={cargar} off={cargando} />
      </View>

      {lista.map((x) => {
        const soyYo = x.id === yo?.id;
        return (
          <Caja key={x.id} style={x.activo ? undefined : { backgroundColor: '#eceff1' }}>
            <Text style={u.negrita}>{x.usuario}{soyYo ? '  (tu)' : ''}{x.activo ? '' : '  - desactivado'}</Text>
            <View style={u.fila}>
              {ROLES.map(([r, n]) => (
                <Chip key={r} t={n} on={x.rol === r} onPress={() => { if (x.rol !== r) void hacer(() => editarUsuario(x.id, { rol: r })); }} />
              ))}
            </View>
            <View style={u.fila}>
              <Boton t={editando === x.id ? 'Cerrar' : 'Editar'} gris onPress={() => abrirEdicion(x)} />
              <Boton t={x.activo ? 'Desactivar' : 'Activar'} gris onPress={() => void hacer(() => editarUsuario(x.id, { activo: !x.activo }))} />
              <Boton t="Borrar" rojo onPress={() => confirmarBorrado(x)} />
            </View>
            {editando === x.id && (
              <View style={{ marginTop: 6 }}>
                <Text style={u.chico}>Nombre de usuario</Text>
                <TextInput style={u.entrada} value={eUsuario} onChangeText={setEUsuario} autoCapitalize="none" autoCorrect={false} />
                <Text style={u.chico}>Contrasena nueva (vacia = no cambiar)</Text>
                <TextInput style={u.entrada} value={eClave} onChangeText={setEClave} secureTextEntry autoCapitalize="none" />
                <Boton t="Guardar cambios" onPress={() => guardar(x)} />
              </View>
            )}
          </Caja>
        );
      })}
    </ScrollView>
  );
}
