import { reactive, ref } from "vue";
import { atenderLlamado, listarLlamados, marcarEnCamino } from "../api/pedidos";
import { useAuthStore } from "../stores/auth";
import { retirarAviso } from "./push";

/**
 * Los llamados que le tocan a quien usa este aparato (SPEC-028, sección B).
 *
 * Estado del MÓDULO, no de un componente: cada pantalla del personal trae su
 * propio MarcoInterno, así que el aviso se desmonta y se vuelve a montar en
 * cada navegación. Si lo que ya sonó, o la alerta que el mesero minimizó,
 * viviera en el componente, cada cambio de pantalla volvería a empezar.
 *
 * Lo comparten el aviso flotante (`AvisoLlamados`) y el Salón: los dos
 * responden con las mismas funciones y se enteran por estos eventos:
 *
 * - `menuflow:llamado` `{id, estado}` — un llamado cambió desde este aparato
 *   (`en_camino`, `atendido`, o `pendiente` si no se pudo y vuelve atrás).
 * - `menuflow:salon-cambio` — algo cambió en las mesas: recargar el salón ya.
 */
export const llamados = ref([]);
/** Alertas que el mesero bajó a tarjeta sin responder (p. ej. está cobrando). */
export const minimizados = reactive(new Set());
/** Tarjetas cerradas con la ×. Siguen en el Salón. */
export const ocultos = reactive(new Set());

const sonados = new Set();
// Sube al empezar y al terminar cada respuesta: una consulta que iba por la
// red en ese rato trae el estado de antes y se descarta.
let version = 0;

export function emitir(nombre, detail) {
  window.dispatchEvent(new CustomEvent(nombre, { detail }));
}

/**
 * Consulta y deja `llamados` al día. Devuelve los pendientes que aún no han
 * sonado en este aparato. Los errores pasan a quien llama (403 = sin permiso).
 */
export async function consultarLlamados() {
  const v = version;
  const lista = await listarLlamados();
  if (v !== version) return [];

  // Al desaparecer un llamado se olvida todo lo suyo: si pasó a otro mesero y
  // la ronda lo trae de vuelta, tiene que volver a sonar.
  const vivos = new Set(lista.map((l) => l.id));
  for (const conjunto of [sonados, minimizados, ocultos]) {
    for (const id of [...conjunto]) if (!vivos.has(id)) conjunto.delete(id);
  }

  llamados.value = lista;
  const nuevos = lista.filter((l) => esperando(l) && !sonados.has(l.id));
  nuevos.forEach((l) => sonados.add(l.id));
  return nuevos;
}

export function olvidarLlamados() {
  version += 1;
  llamados.value = [];
  sonados.clear();
  minimizados.clear();
  ocultos.clear();
}

/** Nadie ha respondido todavía. */
export const esperando = (l) => l.estado !== "en_camino" && l.estado !== "atendido";
/** Lo llevo yo: respondí «Voy en camino» y falta «Ya los atendí». */
export const loLlevo = (l) => l.estado === "en_camino" && l.mio !== false;

/**
 * ¿Ese mesero (`{id, nombre}`) es quien usa este aparato? Si el perfil no trae
 * `id` se compara el nombre, que sirve cuando la persona solo tiene usuario.
 */
export function soyYo(mesero) {
  if (!mesero) return false;
  const auth = useAuthStore();
  const miId = auth.perfil?.id;
  return miId != null ? mesero.id === miId : mesero.nombre === auth.usuario;
}

/**
 * ¿Me buscan A MÍ, por mi nombre? Es lo que merece la alerta grande. No basta
 * `para_mi`: a caja también le llega en `true` lo que nadie más respondió, y
 * eso es una tarjeta — quien cobra no puede tener la pantalla tapada por una
 * mesa que no es suya.
 */
export function esMiLlamado(l) {
  if (!l.para_mi || l.destinatario_id == null) return false;
  const deCaja = useAuthStore().roles.some((r) => r === "cajero" || r === "admin");
  return !deCaja || soyYo({ id: l.destinatario_id, nombre: l.destinatario_nombre });
}

function quitar(id) {
  llamados.value = llamados.value.filter((l) => l.id !== id);
}

/**
 * Las dos respuestas. Optimistas: la pantalla cambia ya. Devuelven
 * `{ok, conflicto, mensaje}`: `conflicto` (409) es que otro ya va o ya la
 * atendió — tampoco hay nada más que hacer aquí, solo contarlo.
 */
async function responder(llamado, estado, llamada, textoConflicto) {
  const antes = llamados.value;
  version += 1;
  if (estado === "atendido") quitar(llamado.id);
  else {
    // Desde el Salón se puede responder el de otro, que no estaba en mi lista.
    const base = antes.some((l) => l.id === llamado.id) ? antes : [...antes, llamado];
    llamados.value = base.map((l) => (l.id === llamado.id ? { ...l, estado, mio: true } : l));
  }
  emitir("menuflow:llamado", { id: llamado.id, estado });
  try {
    await llamada(llamado.id);
    if (llamado.mesa_codigo) retirarAviso(`llamado-${llamado.mesa_codigo}`);
    emitir("menuflow:salon-cambio");
    return { ok: true, conflicto: false, mensaje: "" };
  } catch (e) {
    if (e.response?.status === 409) {
      quitar(llamado.id);
      if (llamado.mesa_codigo) retirarAviso(`llamado-${llamado.mesa_codigo}`);
      // No quedó cerrado por mí: quizá otro va en camino, y el Salón debe verlo.
      emitir("menuflow:llamado", { id: llamado.id, estado: "en_camino" });
      emitir("menuflow:salon-cambio");
      return { ok: false, conflicto: true, mensaje: e.response.data?.detalle || textoConflicto };
    }
    const original = antes.find((l) => l.id === llamado.id);
    quitar(llamado.id);
    if (original) llamados.value = [original, ...llamados.value];
    emitir("menuflow:llamado", { id: llamado.id, estado: llamado.estado ?? "pendiente" });
    return { ok: false, conflicto: false, mensaje: "No se pudo avisar. Revisa la conexión e inténtalo de nuevo." };
  } finally {
    version += 1;
  }
}

/** «Voy en camino». */
export function irEnCamino(llamado) {
  return responder(llamado, "en_camino", marcarEnCamino, "Otra persona ya va a esa mesa.");
}

/** «Ya los atendí». */
export function cerrarLlamado(llamado) {
  return responder(llamado, "atendido", atenderLlamado, "Esa mesa ya la tiene otra persona.");
}
