<script setup>
/**
 * «2 pedidos listos: Mesa 1 y Mesa 3» (SPEC-028, «Pedidos listos»): una sola
 * tarjeta para todo lo que el mesero puede recoger. Verde, para no confundirla
 * de reojo con la roja del cliente que llama.
 *
 * Un renglón siempre: sale sola mientras el mesero trabaja y no le puede quitar
 * media pantalla. Con varios, «Ver» la despliega ENCIMA del contenido, con cada
 * mesa, dónde se recoge y su botón. Así nadie responde por una que no leyó.
 */
import { computed, ref, watch } from "vue";
import { enumerar } from "../lib/pedidosListos";

const props = defineProps({
  grupos: { type: Array, required: true },
  haceCuanto: { type: Function, required: true },
  // Lo que hay arriba en la pila: si cambia, esta tarjeta entera se corre.
  encima: { type: String, default: "" },
});
const emit = defineEmits(["voy"]);

const uno = computed(() => props.grupos.length === 1);
const pedida = ref(false);
const abierta = computed(() => pedida.value && !uno.value);
watch(uno, (si) => si && (pedida.value = false));

const titulo = computed(() => (uno.value ? `${props.grupos[0].destino}: pedido listo` : `${props.grupos.length} pedidos listos`));

function detalle(g) {
  return `${enumerar(g.estaciones)} · ${props.haceCuanto(g.desde)}${g.falta ? " · falta otra parte" : ""}`;
}

/**
 * Al responder, la fila de abajo sube al mismo sitio; y si llega otra mesa,
 * entra donde estaba el botón. Un dedo que ya iba bajando no puede responder
 * por una mesa que la persona no alcanzó a leer.
 */
const ESPERA_MS = 500;
let quietaDesde = Date.now();
watch([() => props.grupos.map((g) => g.ids).join("|"), abierta, () => props.encima], () => (quietaDesde = Date.now()));
const firme = () => Date.now() - quietaDesde >= ESPERA_MS;

function voy(ids) {
  if (firme()) emit("voy", ids);
}
function alternar() {
  if (firme()) pedida.value = !pedida.value;
}
</script>

<template>
  <div class="tarjeta pointer-events-auto flex flex-col rounded-[18px] shadow-[0_0_0_2px_var(--color-emerald-700),0_12px_32px_rgba(0,0,0,.18)]">
    <!-- Solo este renglón pide sitio a la pantalla; lo desplegado va encima. -->
    <div data-ocupa class="flex flex-none items-center gap-3 p-2.5 pl-3">
      <span class="grid size-10 flex-none place-items-center rounded-xl bg-emerald-700 text-white" aria-hidden="true">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 18h18M5 18a7 7 0 0 1 14 0M12 11V8M10 8h4" /></svg>
      </span>
      <p class="min-w-0 flex-1 text-[15px] leading-snug text-panel-tinta">
        <strong class="block truncate font-extrabold">{{ titulo }}</strong>
        <span class="block truncate text-[13px] font-semibold text-ajustes-texto-2">{{ uno ? detalle(grupos[0]) : enumerar(grupos.map((g) => g.destino)) }}</span>
      </p>
      <button
        v-if="uno" @click="voy(grupos[0].ids)"
        class="pulsa min-h-11 flex-none cursor-pointer rounded-xl bg-emerald-700 px-4 text-[14px] font-extrabold text-white"
      >Voy por él</button>
      <button
        v-else @click="alternar" :aria-expanded="abierta" aria-controls="listos-por-mesa"
        class="pulsa min-h-11 flex-none cursor-pointer rounded-xl px-5 text-[14px] font-extrabold"
        :class="abierta ? 'bg-black/6 text-panel-tinta' : 'bg-emerald-700 text-white'"
      >{{ abierta ? "Cerrar" : "Ver" }}</button>
    </div>

    <div v-if="abierta" id="listos-por-mesa" class="lista flex min-h-0 flex-col px-3 pb-2.5">
      <ul class="min-h-0 flex-1 divide-y divide-black/8 overflow-y-auto overscroll-contain border-t border-black/8">
        <li v-for="g in grupos" :key="g.clave" class="flex items-center gap-3 py-1.5">
          <p class="min-w-0 flex-1 text-[15px] leading-snug text-panel-tinta">
            <strong class="font-extrabold break-words">{{ g.destino }}</strong>
            <span class="block text-[13px] font-semibold text-ajustes-texto-2">{{ detalle(g) }}</span>
          </p>
          <button
            @click="voy(g.ids)" :aria-label="`Voy por el pedido de ${g.destino}`"
            class="pulsa min-h-11 flex-none cursor-pointer rounded-xl bg-emerald-700/12 px-5 text-[14px] font-extrabold text-emerald-900"
          >Voy</button>
        </li>
      </ul>
      <button
        @click="voy(grupos.flatMap((g) => g.ids))"
        class="pulsa mt-1 min-h-11 w-full flex-none cursor-pointer rounded-xl bg-emerald-700 px-4 text-[15px] font-extrabold text-white"
      >Voy por los {{ grupos.length }}</button>
    </div>
  </div>
</template>

<style scoped>
.tarjeta {
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%);
}
/* Que «Voy por los N» quede siempre a la vista, también con el teléfono
   acostado: lo que no quepa se desplaza dentro de la lista. */
.lista { max-height: calc(100dvh - var(--marco-cabecera) - var(--avisos-llamado, 0px) - 1.5rem); }
.pulsa { transition: transform 100ms ease-out, background-color 150ms; }
.pulsa:active { transform: scale(0.97); }
@media (prefers-reduced-motion: reduce) {
  .pulsa:active { transform: none; }
}
@media (prefers-reduced-transparency: reduce) {
  .tarjeta { background: #fff; backdrop-filter: none; -webkit-backdrop-filter: none; }
}
</style>
