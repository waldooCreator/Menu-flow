<script setup>
/**
 * Navegación del personal (SPEC-021): barra fija en PC, cajón en teléfono y
 * tablet.
 *
 * Los grupos van siempre abiertos. Plegados dejaban la barra casi vacía y
 * escondían «Ventas» o «Cocina» detrás de un toque más; abiertos caben todos,
 * y si la pantalla es baja la lista se desplaza.
 *
 * Aquí viven también el nombre del restaurante, quién está usando el equipo y
 * «Salir»: junto a la campana, un toque sin querer cerraba la sesión en pleno
 * servicio.
 */
import { nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { bloquearScroll, liberarScroll } from "../lib/bloqueoScroll";
import { abrirCapa } from "../lib/capas";

const props = defineProps({
  grupos: { type: Array, required: true },
  nombre: { type: String, default: "" },
  persona: { type: String, default: "" }, // «Ana Pérez»
  usuario: { type: String, default: "" }, // con lo que entra: «ana»
  plegada: { type: Boolean, default: false },
  movilAbierta: { type: Boolean, default: false },
});
const emit = defineEmits(["alternar-plegada", "cerrar-movil", "salir"]);
const route = useRoute();
const cajon = ref(null);
let volverA = null;
let capa = null;

const ICONOS = {
  qr: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM15 15h2v2h-2zM18 18h2v2h-2z",
  salon: "M3.5 5.5h17l1 4h-19zM5.5 9.5 4.5 19M18.5 9.5l1 9.5M12 9.5V19M9 19h6",
  pedido: "M8.500 5H6v15.500h12V5h-2.500M9 3.500h6V7H9zM9 11.500h6M9 15.500h4",
  cuenta: "M6 3h12v18H6zM9 7h6M9 11h6M9 15h4",
  turno: "M12 6v6l4 2M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0z",
  libro: "M12 6.5C10 5 7 4.5 4 4.5v13.500c3 0 6 .5 8 2 2-1.500 5-2 8-2V4.500c-3 0-6 .5-8 2zM12 6.500V20",
  activos: "M4 18h16M6 15V9M12 15V5M18 15v-3",
  ventas: "M5 19V5h14v14zM8 15l2-3 2 2 4-5",
  reporte: "M5 19V5h14v14zM8 15v-3M12 15V8M16 15v-6",
  clientes: "M5 19a7 7 0 0 1 14 0M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  cocina: "M4 14h16M6 14V8h12v6M8 8V5h3v3M13 8V5h3v3M4 18h16",
  ajustes: "M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM19 12a7 7 0 0 0-.1-1l2-1.5-2-3.4-2.3 1a8 8 0 0 0-1.8-1L14.5 3h-5l-.3 2.1a8 8 0 0 0-1.8 1l-2.3-1-2 3.4L5.1 11a7 7 0 0 0 0 2l-2 1.5 2 3.4 2.3-1a8 8 0 0 0 1.8 1l.3 2.1h5l.3-2.1a8 8 0 0 0 1.8-1l2.3 1 2-3.4-2-1.5c.1-.3.1-.7.1-1z",
};

/**
 * Un destino está activo en su ruta y en las rutas que se declaran suyas
 * (`meta.destinoNav`): las trece secciones de Ajustes (SPEC-027) marcan la
 * única entrada «Ajustes».
 */
function activo(destino) {
  return route.name === destino.ruta || route.meta.destinoNav === destino.ruta;
}

function controlarTeclado(evento) {
  // La alerta de llamado puede salir encima del cajón: su teclado es suyo.
  if (!capa?.esLaDeEncima() || document.querySelector("dialog[open]")) return;
  if (evento.key === "Escape") {
    emit("cerrar-movil");
    return;
  }
  if (evento.key !== "Tab") return;
  const elementos = [...(cajon.value?.querySelectorAll("a, button") ?? [])]
    .filter((elemento) => !elemento.disabled);
  if (!elementos.length) return;
  const primero = elementos[0];
  const ultimo = elementos.at(-1);
  if (evento.shiftKey && document.activeElement === primero) {
    evento.preventDefault();
    ultimo.focus();
  } else if (!evento.shiftKey && document.activeElement === ultimo) {
    evento.preventDefault();
    primero.focus();
  }
}

watch(() => props.movilAbierta, async (abierta) => {
  if (abierta) {
    volverA = document.activeElement;
    capa = abrirCapa(() => emit("cerrar-movil"));
    bloquearScroll();
    await nextTick();
    cajon.value?.querySelector("a, button")?.focus();
  } else {
    soltar();
    if (volverA?.isConnected) volverA.focus();
  }
});

function soltar() {
  if (!capa) return;
  capa.quitar();
  capa = null;
  liberarScroll();
}

onMounted(() => document.addEventListener("keydown", controlarTeclado));
onUnmounted(() => {
  soltar();
  document.removeEventListener("keydown", controlarTeclado);
});
</script>

<template>
  <aside
    class="fixed inset-y-0 left-0 z-50 hidden flex-col border-r border-ajustes-borde bg-ajustes-lista transition-[width] duration-200 ease-out lg:flex"
    :class="plegada ? 'w-[72px]' : 'w-[264px]'"
  >
    <div class="flex h-(--marco-cabecera) shrink-0 items-center gap-2 px-3.5" :class="plegada ? 'justify-center' : 'justify-between'">
      <!-- Lo único de la barra que lleva la letra del cliente: su nombre. -->
      <strong v-if="!plegada" class="marca min-w-0 truncate pl-1.5 text-[20px] leading-tight">{{ nombre }}</strong>
      <button
        @click="emit('alternar-plegada')"
        :aria-label="plegada ? 'Abrir barra lateral' : 'Plegar barra lateral'"
        :title="plegada ? 'Abrir barra lateral' : 'Plegar barra lateral'"
        class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-xl text-ajustes-texto-2 hover:bg-black/5"
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="3" /><path d="M9.5 4.5v15" /></svg>
      </button>
    </div>
    <nav class="flex-1 overflow-y-auto px-3 pt-2 pb-4" aria-label="Navegación del personal">
      <section
        v-for="(grupo, i) in grupos" :key="grupo.id" :aria-label="grupo.titulo"
        :class="plegada && i > 0 ? 'mt-2 border-t border-ajustes-borde pt-2' : 'mb-2.5'"
      >
        <h2 v-if="!plegada && grupo.destinos.length > 1" class="mb-1 px-3 text-[13px] font-bold text-ajustes-texto-3">{{ grupo.titulo }}</h2>
        <RouterLink
          v-for="destino in grupo.destinos" :key="destino.ruta"
          :to="{ name: destino.ruta }"
          :title="plegada ? destino.texto : undefined"
          :aria-label="destino.texto"
          :aria-current="activo(destino) ? 'page' : undefined"
          class="aj-pulsa mb-0.5 flex min-h-11 items-center gap-3 rounded-[10px] px-3 text-[15px] font-semibold"
          :class="activo(destino) ? 'bg-panel-marca text-white' : 'text-panel-tinta hover:bg-black/[0.05]'"
        >
          <svg class="size-5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path :d="ICONOS[destino.icono]" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          <span v-if="!plegada" class="truncate">{{ destino.texto }}</span>
        </RouterLink>
      </section>
    </nav>
    <div class="flex shrink-0 items-center gap-2 border-t border-ajustes-borde p-3" :class="{ 'justify-center': plegada }">
      <p v-if="!plegada && persona" class="min-w-0 flex-1 pl-3 leading-tight">
        <span class="block truncate text-[15px] font-semibold">{{ persona }}</span>
        <span v-if="usuario && usuario !== persona" class="block truncate text-[13px] text-ajustes-texto-2">{{ usuario }}</span>
      </p>
      <button
        @click="emit('salir')" aria-label="Salir" :title="plegada ? 'Salir' : undefined"
        class="aj-pulsa inline-flex min-h-11 min-w-11 shrink-0 items-center justify-center gap-2 rounded-[10px] px-3 text-[15px] font-semibold text-ajustes-texto-2 hover:bg-alerta/8 hover:text-alerta"
      >
        <svg class="size-5 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M15 8l4 4-4 4M19 12H9" /></svg>
        <span v-if="!plegada">Salir</span>
      </button>
    </div>
  </aside>

  <!-- El cajón entra desde la izquierda y se va por ahí mismo -->
  <Transition name="cajon">
    <div v-if="movilAbierta" class="fixed inset-0 z-[65] flex bg-[rgb(20_24_20/0.36)] lg:hidden" @click.self="emit('cerrar-movil')">
      <div
        ref="cajon" role="dialog" aria-modal="true" aria-label="Menú"
        class="cajon flex h-full w-[min(84vw,320px)] flex-col bg-ajustes-lista shadow-2xl"
      >
        <div class="flex min-h-16 shrink-0 items-center justify-between gap-2 pt-[env(safe-area-inset-top)] pr-2.5 pl-5">
          <strong class="marca min-w-0 truncate text-[21px] leading-tight">{{ nombre || "Menú" }}</strong>
          <button @click="emit('cerrar-movil')" aria-label="Cerrar menú" class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-full bg-black/6 text-ajustes-texto-2">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </div>
        <nav class="flex-1 overflow-y-auto overscroll-contain px-3 pt-1 pb-3" aria-label="Navegación del personal">
          <section v-for="grupo in grupos" :key="grupo.id" :aria-label="grupo.titulo" class="mb-3.5">
            <h2 v-if="grupo.destinos.length > 1" class="mb-1 px-3 text-[13px] font-bold text-ajustes-texto-3">{{ grupo.titulo }}</h2>
            <RouterLink
              v-for="destino in grupo.destinos" :key="destino.ruta" :to="{ name: destino.ruta }"
              @click="emit('cerrar-movil')" :aria-current="activo(destino) ? 'page' : undefined"
              class="aj-pulsa mb-0.5 flex min-h-12 items-center gap-3 rounded-xl px-3 text-[16px] font-semibold"
              :class="activo(destino) ? 'bg-panel-marca text-white' : 'text-panel-tinta'"
            >
              <svg class="size-[22px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path :d="ICONOS[destino.icono]" stroke-linecap="round" stroke-linejoin="round" /></svg>
              <span>{{ destino.texto }}</span>
            </RouterLink>
          </section>
        </nav>
        <div class="flex shrink-0 items-center gap-2 border-t border-ajustes-borde px-3 pt-2.5 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
          <p class="min-w-0 flex-1 pl-3 leading-tight">
            <span class="block truncate text-[15px] font-semibold">{{ persona }}</span>
            <span v-if="usuario && usuario !== persona" class="block truncate text-[13px] text-ajustes-texto-2">{{ usuario }}</span>
          </p>
          <button
            @click="emit('salir')"
            class="aj-pulsa inline-flex min-h-12 shrink-0 items-center gap-2 rounded-xl px-4 text-[16px] font-semibold text-alerta"
          >
            <svg class="size-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M15 8l4 4-4 4M19 12H9" /></svg>
            Salir
          </button>
        </div>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.marca {
  font-family: var(--f-display), var(--font-ajustes);
  font-weight: 700;
}

.cajon-enter-active { transition: opacity 180ms ease-out; }
.cajon-leave-active { transition: opacity 200ms ease-in; }
/* Sin el resorte: su rebote separaría el cajón del borde de la pantalla. */
.cajon-enter-active .cajon { transition: transform 320ms var(--ease-suave); }
.cajon-leave-active .cajon { transition: transform 200ms ease-in; }
.cajon-enter-from,
.cajon-leave-to { opacity: 0; }
.cajon-enter-from .cajon,
.cajon-leave-to .cajon { transform: translateX(-100%); }

@media (prefers-reduced-motion: reduce) {
  .cajon-enter-from .cajon,
  .cajon-leave-to .cajon { transform: none; }
}
</style>
