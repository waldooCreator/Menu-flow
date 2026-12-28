<script setup>
/**
 * Centro de notificaciones del mesero (SPEC-006): burbuja con contador.
 *
 * Solo las muestra. Quien consulta, suena y saca la alerta de lo que está listo
 * es el marco (`lib/pedidosListos.js`), que está en todas las pantallas; esta
 * campana solo en algunas.
 */
import { ref, computed, onUnmounted, watch } from "vue";
import { entregarPedido } from "../api/pedidos";
import { emitir } from "../lib/llamados";
import { consultarNotificaciones, esPedidoDirecto, marcarLeidas, notificaciones } from "../lib/pedidosListos";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();
// Las notificaciones son de quien toma pedidos: a quien solo maneja la caja
// el servidor le responde 403, así que ni se pregunta ni se muestra la campana.
const permitido = computed(() => auth.puede("servicio.pedidos"));
const ESTADOS = {
  pendiente: "En cocina", en_preparacion: "Preparándose", listo: "Listo para llevar",
  entregado: "Entregado", anulado: "Anulado",
};

const abierta = ref(false);
const entregando = ref(null);

const noLeidas = computed(() => notificaciones.value.filter((n) => !n.leida).length);

const porPedido = computed(() => {
  const mapa = new Map();
  for (const n of notificaciones.value) {
    if (!mapa.has(n.pedido_id)) {
      mapa.set(n.pedido_id, { pedidoId: n.pedido_id, estado: n.estado_pedido, items: [] });
    }
    mapa.get(n.pedido_id).items.push(n);
  }
  return [...mapa.values()];
});

/**
 * Con solo el aviso de que la mesa pidió, la comida apenas entró a cocina:
 * ofrecer «Marcar entregado» ahí invitaría a cerrar un pedido que nadie ha llevado.
 */
function porEntregar(grupo) {
  if (["entregado", "anulado"].includes(grupo.estado)) return false;
  return grupo.estado === "listo" || grupo.items.some((n) => !esPedidoDirecto(n));
}

// Sin red queda lo que ya se tenía; el marco vuelve a intentar solo.
const cargar = () => consultarNotificaciones().catch(() => {});

async function alternar() {
  abierta.value = !abierta.value;
  if (!abierta.value) return;
  await cargar();
  // Al abrir se dan por leídas, menos lo que sigue esperando en la estación:
  // eso se responde con «Voy», y mirar la campana no es ir por la comida.
  marcarLeidas(notificaciones.value.filter((n) => !n.leida && !n.por_recoger).map((n) => n.id));
}

async function entregar(pedidoId) {
  if (entregando.value) return;
  entregando.value = pedidoId;
  try {
    await entregarPedido(pedidoId);
    await cargar();
  } catch (e) {
    emitir("menuflow:aviso", {
      texto: e.response?.data?.detalle || `No se pudo entregar el pedido #${pedidoId}. Revise la conexión e intente de nuevo.`,
      tipo: "mal",
    });
  } finally {
    entregando.value = null;
  }
}

/* Se cierra como cualquier menú: tocando afuera o con Escape. */
const raiz = ref(null);
const boton = ref(null);
function alTocar(e) {
  if (!raiz.value?.contains(e.target)) abierta.value = false;
}
function alTeclado(e) {
  if (e.key !== "Escape" || document.querySelector("dialog[open]")) return;
  abierta.value = false;
  boton.value?.focus();
}
watch(abierta, (si) => {
  const accion = si ? "addEventListener" : "removeEventListener";
  document[accion]("pointerdown", alTocar);
  document[accion]("keydown", alTeclado);
});
onUnmounted(() => {
  document.removeEventListener("pointerdown", alTocar);
  document.removeEventListener("keydown", alTeclado);
});
</script>

<template>
  <div v-if="permitido" ref="raiz" class="relative">
    <button
      ref="boton" @click="alternar" :aria-expanded="abierta"
      :aria-label="noLeidas ? `Notificaciones, ${noLeidas} sin leer` : 'Notificaciones'"
      class="aj-pulsa relative grid size-11 place-items-center rounded-full bg-black/5 text-panel-marca"
    >
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.300 21a1.940 1.940 0 0 0 3.400 0" />
      </svg>
      <span
        v-if="noLeidas > 0" aria-hidden="true"
        class="absolute -top-0.5 -right-0.5 inline-flex h-[22px] min-w-[22px] items-center justify-center rounded-full bg-alerta px-1 text-[13px] font-bold text-white tabular-nums ring-2 ring-ajustes-fondo"
      >{{ noLeidas > 99 ? "99+" : noLeidas }}</span>
    </button>

    <!-- En teléfono el panel es una hoja fija a lo ancho (anclarlo al botón
         lo sacaba por el borde izquierdo); desde sm vuelve a ser un menú
         colgado de la campana. -->
    <Transition name="menu">
      <div
        v-if="abierta" role="region" aria-label="Notificaciones"
        class="menu fixed inset-x-3 top-[calc(var(--marco-cabecera)+0.25rem)] z-70 max-h-[70dvh] overflow-y-auto overscroll-contain rounded-[20px] bg-white p-4 shadow-flotante sm:absolute sm:inset-x-auto sm:top-13 sm:right-0 sm:max-h-[min(34rem,75dvh)] sm:w-[22rem]"
      >
        <h2 class="mb-2 text-[17px] font-extrabold tracking-[-0.01em]">Notificaciones</h2>

        <p v-if="porPedido.length === 0" class="py-5 text-center text-[15px] text-ajustes-texto-2">
          Nada pendiente por ahora.
        </p>

        <div
          v-for="grupo in porPedido" :key="grupo.pedidoId"
          class="border-t border-ajustes-separador py-3 last:pb-0"
        >
          <p class="mb-1 flex items-baseline justify-between gap-3 text-[15px] font-bold">
            Pedido #{{ grupo.pedidoId }}
            <span class="text-[13px] font-semibold" :class="grupo.estado === 'listo' ? 'text-emerald-800' : 'text-ajustes-texto-3'">{{ ESTADOS[grupo.estado] || grupo.estado }}</span>
          </p>
          <ul class="text-[15px] leading-snug text-ajustes-texto-2">
            <li
              v-for="it in grupo.items" :key="it.id" class="py-0.5"
              :class="{ 'font-bold text-panel-tinta': esPedidoDirecto(it) }"
            >{{ it.mensaje }}</li>
          </ul>
          <button
            v-if="porEntregar(grupo)"
            @click="entregar(grupo.pedidoId)"
            :disabled="entregando === grupo.pedidoId"
            class="aj-boton mt-2.5 w-full"
          >{{ entregando === grupo.pedidoId ? "Guardando…" : "Marcar entregado" }}</button>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
/* Crece desde la campana, que es de donde sale, y vuelve a ella. */
.menu { transform-origin: calc(100% - 1.5rem) top; }
.menu-enter-active { transition: transform 260ms var(--ease-resorte), opacity 140ms ease-out; }
.menu-leave-active { transition: transform 140ms ease-in, opacity 140ms ease-in; }
.menu-enter-from,
.menu-leave-to { opacity: 0; transform: scale(0.94) translateY(-6px); }
@media (prefers-reduced-motion: reduce) {
  .menu-enter-from,
  .menu-leave-to { transform: none; }
}
</style>
