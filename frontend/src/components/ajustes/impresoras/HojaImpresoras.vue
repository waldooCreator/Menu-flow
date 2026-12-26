<script setup>
/**
 * La hoja donde se conecta un computador o se agrega una impresora: sube
 * desde abajo en el celular y es una tarjeta centrada en el PC (SPEC-027
 * §7). Quien la usa pone el contenido en el slot, que se monta al abrir y
 * se desmonta al cerrar: cada vez se empieza de cero.
 *
 * Va por debajo del diálogo de `preguntar()` (z 70), que puede salir encima.
 */
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { dialogo } from "../../../lib/ajustes";
import { bloquearScroll, liberarScroll } from "../../../lib/bloqueoScroll";

const props = defineProps({
  abierta: { type: Boolean, default: false },
  titulo: { type: String, required: true },
});
const emit = defineEmits(["cerrar"]);

const idTitulo = useId();
const hoja = ref(null);
let vuelveA = null; // a quién devolverle el foco al cerrar
let bloqueada = false;

async function alCambiar(abierta) {
  if (abierta) {
    vuelveA = document.activeElement;
    if (!bloqueada) bloquearScroll();
    bloqueada = true;
    await nextTick();
    hoja.value?.focus();
    return;
  }
  if (bloqueada) liberarScroll();
  bloqueada = false;
  vuelveA?.focus?.();
  vuelveA = null;
}
watch(() => props.abierta, alCambiar);

function teclado(evento) {
  if (!props.abierta || dialogo.value) return;
  if (evento.key === "Escape") {
    evento.preventDefault();
    emit("cerrar");
    return;
  }
  if (evento.key !== "Tab") return;
  // Tab no se escapa a la página de atrás.
  const focos = [...(hoja.value?.querySelectorAll("button, input, select, summary, a[href]") ?? [])]
    .filter((el) => !el.disabled && el.offsetParent !== null);
  if (!focos.length) return;
  const actual = document.activeElement;
  const dentro = hoja.value.contains(actual) && actual !== hoja.value;
  if (evento.shiftKey && (!dentro || actual === focos[0])) {
    evento.preventDefault();
    focos.at(-1).focus();
  } else if (!evento.shiftKey && (!hoja.value.contains(actual) || actual === focos.at(-1))) {
    evento.preventDefault();
    focos[0].focus();
  }
}

onMounted(() => {
  document.addEventListener("keydown", teclado);
  if (props.abierta) alCambiar(true);
});
onBeforeUnmount(() => {
  document.removeEventListener("keydown", teclado);
  if (bloqueada) liberarScroll();
});
</script>

<template>
  <Teleport to="body">
    <Transition name="aj-dialogo">
      <div
        v-if="abierta"
        class="aj-raiz fixed inset-0 z-[60] flex items-end justify-center bg-[rgb(20_24_20/0.32)] font-ajustes text-panel-tinta antialiased sm:items-center sm:p-4"
        @click.self="emit('cerrar')"
      >
        <div
          ref="hoja" role="dialog" aria-modal="true" :aria-labelledby="idTitulo" tabindex="-1"
          class="aj-hoja flex max-h-[92dvh] w-full max-w-[34rem] flex-col rounded-t-[22px] bg-ajustes-fondo shadow-[0_20px_60px_rgb(0_0_0/0.25)] outline-none! sm:rounded-[22px]"
        >
          <header class="flex shrink-0 items-center gap-3 px-5 pt-4 pb-3 sm:px-6 sm:pt-5">
            <h2 :id="idTitulo" class="min-w-0 flex-1 text-[22px] leading-tight font-extrabold tracking-[-0.01em]">{{ titulo }}</h2>
            <button
              type="button" aria-label="Cerrar" @click="emit('cerrar')"
              class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-full bg-black/[0.06]"
            >
              <svg class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
            </button>
          </header>
          <div class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pt-1 pb-[max(1.25rem,env(safe-area-inset-bottom))] sm:px-6 sm:pb-6">
            <slot />
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>
