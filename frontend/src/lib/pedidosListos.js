import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { listarNotificaciones, marcarNotificacionLeida } from "../api/pedidos";
import { useAuthStore } from "../stores/auth";
import { emitir } from "./llamados";
import { retirarAviso } from "./push";
import { tonoListo, tonoSuave } from "./sonido";

/**
 * Las notificaciones de los pedidos del mesero (SPEC-006) y la alerta de lo que
 * ya puede recoger (SPEC-028, «Pedidos listos»).
 *
 * Estado del MÓDULO, igual que `llamados.js`: el aviso se desmonta en cada
 * navegación, y si lo que ya sonó viviera en él, cada cambio de pantalla
 * volvería a empezar. La consulta la hace solo el marco; la campana lee de aquí.
 */
export const notificaciones = ref([]);

const ETIQUETA_PUSH = "listos"; // la misma de backend/pedidos/listos.py
const CADA_CONSULTA_MS = 3000;
const CADA_RECORDATORIO_MS = 30_000;

let sonados = new Set();
let ultimoTono = 0;
let token = null; // de quién es lo que hay cargado
// Sube con cada respuesta: una consulta que iba por la red en ese rato trae
// como nueva la que se acaba de responder.
let version = 0;
const enCamino = new Set(); // ids respondidos que el servidor aún no confirma
let hubo = true; // ¿puede quedar un aviso en la bandeja del teléfono?
// Un cliente está llamando: su timbre manda. Lo pone el marco.
let callado = () => false;

export async function consultarNotificaciones() {
  const v = version;
  const lista = await listarNotificaciones();
  if (v !== version) return;
  // Solo se respetan los que van en camino: con mala señal una respuesta puede
  // colgarse minutos, y lo demás tiene que seguir llegando.
  notificaciones.value = lista.map((n) => (enCamino.has(n.id) ? { ...n, leida: true } : n));
  limpiarBandeja();
  // Detrás de la alerta roja no se vería: espera a que la respondan.
  if (!callado()) anunciarPedidosDirectos();
}

/** El aviso del teléfono nombra a todos: solo se quita cuando no queda ninguno. */
function limpiarBandeja() {
  const hay = listos.value.length > 0;
  if (hubo && !hay) retirarAviso(ETIQUETA_PUSH);
  hubo = hay;
}

function olvidar() {
  version += 1;
  notificaciones.value = [];
  sonados = new Set();
  ultimoTono = 0;
  hubo = true;
}

function ponerLeidas(ids, leida) {
  notificaciones.value = notificaciones.value.map((n) => (ids.includes(n.id) ? { ...n, leida } : n));
}

/** Se ve de una vez; lo que el servidor no recibió vuelve a quedar sin leer. */
export async function marcarLeidas(ids) {
  if (!ids.length) return true;
  version += 1;
  ids.forEach((id) => enCamino.add(id));
  ponerLeidas(ids, true);
  const resultados = await Promise.allSettled(ids.map(marcarNotificacionLeida));
  // 404: ya no existe, así que tampoco hay nada que responder.
  const fallidas = ids.filter((_, i) =>
    resultados[i].status === "rejected" && resultados[i].reason?.response?.status !== 404);
  ponerLeidas(fallidas, false);
  version += 1;
  ids.forEach((id) => enCamino.delete(id));
  limpiarBandeja();
  return !fallidas.length;
}

/**
 * Lo que espera en la estación, agrupado por mesa: el mesero va a una mesa, no
 * a una comanda. El que más lleva esperando, primero.
 */
export const listos = computed(() => {
  const grupos = new Map();
  for (const n of [...notificaciones.value].reverse()) {
    if (n.leida || !n.por_recoger) continue;
    const g = grupos.get(n.grupo)
      ?? { clave: n.grupo, destino: n.destino, zona: n.zona, ids: [], estaciones: [], desde: n.creada, falta: false };
    g.ids.push(n.id);
    if (!g.estaciones.includes(n.estacion)) g.estaciones.push(n.estacion);
    if (n.estado_pedido !== "listo") g.falta = true;
    grupos.set(n.grupo, g);
  }
  const lista = [...grupos.values()];
  // Dos mesas que se llaman igual en zonas distintas se distinguen por la zona.
  const repetido = (g) => lista.filter((o) => o.destino === g.destino).length > 1;
  return lista.map((g) => (repetido(g) && g.zona ? { ...g, destino: `${g.destino} (${g.zona})` } : g));
});

/** «Mesa 1», «Mesa 1 y Mesa 3», «Mesa 1, Mesa 3 y 2 más». */
export function enumerar(nombres, maximo = 3) {
  const vistos = nombres.length > maximo ? [...nombres.slice(0, maximo - 1), `${nombres.length - maximo + 1} más`] : nombres;
  return vistos.length < 2 ? (vistos[0] ?? "") : `${vistos.slice(0, -1).join(", ")} y ${vistos.at(-1)}`;
}

/* --- «Mesa 7 ya pidió a cocina» ------------------------------------------- */

const CLAVE_AVISADAS = "menuflow-pedidos-avisados";
// Al abrir la app no se anuncia lo que pasó hace rato: eso está en la campana.
const RECIENTE_MS = 3 * 60_000;
const avisadas = new Set(leerAvisadas());

// En la sesión y no solo en memoria: al recargar volvían a salir los mismos.
function leerAvisadas() {
  try {
    return JSON.parse(sessionStorage.getItem(CLAVE_AVISADAS)) ?? [];
  } catch {
    return [];
  }
}

function recordarAvisadas() {
  try {
    sessionStorage.setItem(CLAVE_AVISADAS, JSON.stringify([...avisadas].slice(-50)));
  } catch {
    // Sin almacenamiento: a lo sumo se repite un aviso al recargar.
  }
}

export const esPedidoDirecto = (n) => n.tipo === "pedido_directo";

function anunciarPedidosDirectos() {
  const nuevas = notificaciones.value.filter((n) =>
    esPedidoDirecto(n) && !n.leida && !avisadas.has(n.id)
    && Date.now() - new Date(n.creada).getTime() < RECIENTE_MS);
  if (!nuevas.length) return;
  for (const n of nuevas) avisadas.add(n.id);
  recordarAvisadas();
  // Se ve un aviso a la vez: varias mesas juntas van en uno solo.
  const texto = nuevas.length === 1 ? nuevas[0].mensaje : `${nuevas.length} pedidos nuevos ya están en cocina`;
  emitir("menuflow:aviso", { texto, tipo: "bien" });
  tonoSuave();
  // La mesa quedó ocupada y con cuenta: el salón se pone al día ya.
  emitir("menuflow:salon-cambio");
}

/* --- El que consulta y suena ------------------------------------------------ */

/**
 * Lo usa el marco, una sola vez por pantalla. `callado()` es que un cliente está
 * llamando: su timbre manda, y lo que esté listo suena apenas se responda.
 */
export function usarPedidosListos(hayLlamado) {
  callado = hayLlamado;
  const auth = useAuthStore();
  // Las notificaciones son de quien toma pedidos: a los demás el servidor les
  // responde 403, así que ni se pregunta.
  const activo = computed(() => auth.autenticado && auth.puede("servicio.pedidos"));
  const anuncio = ref(""); // para el lector de pantalla
  let temporizador = null;

  function sonarListos() {
    const ids = listos.value.flatMap((g) => g.ids);
    if (!ids.length || callado()) return;
    const nuevos = listos.value.filter((g) => g.ids.some((id) => !sonados.has(id)));
    if (!nuevos.length && Date.now() - ultimoTono < CADA_RECORDATORIO_MS) return;
    ids.forEach((id) => sonados.add(id));
    ultimoTono = Date.now();
    tonoListo();
    if (nuevos.length) anunciar(nuevos);
  }

  /** Se vacía antes: el lector no repite un texto igual al anterior. */
  async function anunciar(grupos) {
    anuncio.value = "";
    await nextTick();
    anuncio.value = `Listo para recoger: ${grupos.map((g) => `${g.destino}, en ${enumerar(g.estaciones)}`).join("; ")}`;
  }

  // También con la pestaña atrás: el PC de caja o una tableta pueden no tener
  // los avisos del teléfono activados, y este sería su único sonido.
  async function cargar() {
    if (!activo.value) return;
    try {
      await consultarNotificaciones();
    } catch {
      return; // el interceptor de cliente.js ya cierra sesión si el token expiró
    }
    if (!temporizador) return; // la pantalla se cerró mientras contestaba
    sonarListos();
  }

  function detener() {
    clearInterval(temporizador);
    temporizador = null;
  }

  watch(activo, (si) => {
    detener();
    // Otra persona en el mismo aparato no hereda los avisos de la anterior.
    if (!si || token !== auth.token) olvidar();
    token = auth.token;
    if (!si) return;
    temporizador = setInterval(cargar, CADA_CONSULTA_MS);
    cargar();
  }, { immediate: true });

  // Con la app dormida el aviso lo pudo mostrar el teléfono sin que esta página
  // se enterara: al volver se revisa la bandeja aunque aquí no hubiera nada.
  function alVolver() {
    if (document.hidden) return;
    hubo = true;
    cargar();
  }

  onMounted(() => {
    document.addEventListener("visibilitychange", alVolver);
    window.addEventListener("focus", alVolver);
  });
  onBeforeUnmount(() => {
    detener();
    document.removeEventListener("visibilitychange", alVolver);
    window.removeEventListener("focus", alVolver);
  });

  return { anuncio };
}
