<script setup>
/**
 * El marco de la hoja de detalle (SPEC-026, etapa 5; D12): el de un plato y el de una
 * promo, que es un plato (ADR-009). Sube desde abajo en el teléfono y es un panel centrado
 * desde `sm`, sobre el menú oscurecido.
 *
 * Es un <dialog> nativo abierto con showModal(): el navegador da el foco contenido, el
 * fondo inerte y la capa superior, sin código frágil. El diálogo ocupa toda la pantalla y
 * él mismo es el fondo oscuro; su ::backdrop queda transparente. Así Vue mide la
 * transición en el propio diálogo, y con prefers-reduced-motion dura casi 0 (H9).
 *
 * Quien la usa la monta y la desmonta con `v-if`, dentro de <Transition name="hoja">: las
 * clases de esa transición están abajo. Devolver el foco al nombre del plato le toca a quien
 * la monta, en `@after-leave`: mientras la hoja sale, el diálogo sigue modal y la página de
 * fondo no se puede enfocar.
 *
 * Vue manda sobre el cierre. Escape llega como `cancel`: se previene y se emite `cerrar`.
 * El navegador también puede cerrarla por su cuenta: Chrome se salta `cancel`, o no deja
 * cancelarlo, si no hubo interacción con la página (la regla de CloseWatcher, que también
 * rige el botón atrás de Android). Por eso se escucha además `close`, y la hoja se da por
 * cerrada igual.
 */
import { onBeforeUnmount, onMounted, useTemplateRef } from "vue";
import { bloquearScroll, liberarScroll } from "../lib/bloqueoScroll";
import { useDobleToque } from "../lib/dobleToque";

defineProps({
  // El id del título de la hoja: le da al diálogo su nombre para el lector de pantalla.
  tituloId: { type: String, required: true },
  textoCerrar: { type: String, required: true },
});
const emit = defineEmits(["cerrar"]);

const dialogo = useTemplateRef("dialogo");
const { frenar: frenarDobleToque } = useDobleToque();

function alCancelar(evento) {
  evento.preventDefault();
  // Si el navegador no deja cancelarlo, el diálogo se cierra solo y avisa con `close`.
  if (evento.defaultPrevented) emit("cerrar");
}

// Tocar fuera del panel la cierra, pero solo si el toque empezó y terminó en el fondo:
// arrastrar desde el panel (por ejemplo, girando el visor 3D) y soltar fuera no la cierra.
let empezoEnElFondo = false;

function alPresionar(evento) {
  empezoEnElFondo = evento.target === dialogo.value;
}

function alSoltar(evento) {
  if (empezoEnElFondo && evento.target === dialogo.value) emit("cerrar");
  empezoEnElFondo = false;
}

onMounted(() => {
  bloquearScroll();
  const el = dialogo.value;
  // Sin <dialog> modal (iOS anterior a 15.4) se ve igual, por las clases `fixed`, pero sin
  // fondo inerte.
  if (typeof el.showModal === "function") el.showModal();
  else el.setAttribute("open", "");
});

onBeforeUnmount(liberarScroll);
</script>

<template>
  <dialog
    ref="dialogo"
    :aria-labelledby="tituloId"
    class="fixed inset-0 z-[60] m-0 h-dvh max-h-none w-full max-w-none items-end justify-center overflow-clip border-0 bg-black/55 p-0 text-tinta open:flex backdrop:bg-transparent sm:items-center"
    @cancel="alCancelar"
    @close="emit('cerrar')"
    @click.capture="frenarDobleToque"
    @pointerdown="alPresionar"
    @click="alSoltar"
  >
    <div
      class="hoja-panel relative flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-[26px] bg-lienzo sm:max-h-[88dvh] sm:max-w-[560px] sm:rounded-[26px] lg:grid lg:max-w-[940px] lg:grid-cols-2 lg:grid-rows-[minmax(0,1fr)_auto]"
    >
      <!-- Medios: la foto, la inicial o el visor 3D la llenan. El tope de alto deja a la
           vista la ✕ y el pie con el teléfono en horizontal (812 × 375): con solo la
           proporción, la foto mediría 350 px en un panel de 330. En pantallas anchas va
           al lado: así la foto es grande y el texto no se queda sin espacio. -->
      <div class="relative aspect-[16/10] max-h-[45dvh] w-full shrink-0 overflow-hidden lg:row-span-2 lg:aspect-auto lg:h-[min(34rem,88dvh)] lg:max-h-none">
        <slot name="medios" />
      </div>
      <button
        type="button"
        autofocus
        :aria-label="textoCerrar"
        class="absolute top-3 right-3 z-10 grid size-11 cursor-pointer place-items-center rounded-full bg-lienzo text-tinta shadow-sm transition-transform active:scale-[0.94]"
        @click="emit('cerrar')"
      >
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none" />
        </svg>
      </button>

      <div class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 py-5 sm:px-7 lg:pt-16">
        <slot />
      </div>

      <footer
        v-if="$slots.pie"
        class="shrink-0 border-t border-tinta/12 px-5 pt-3 pb-[calc(0.875rem+env(safe-area-inset-bottom))] sm:px-7"
      >
        <slot name="pie" />
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
/* La transición de la hoja (SPEC-026, etapa 5). La aplica <Transition name="hoja"> de quien
   la monta. En el teléfono el panel sube desde abajo; desde `sm` crece un poco y aparece; el
   fondo se funde. Con prefers-reduced-motion, la regla global de style.css deja todas estas
   duraciones en casi 0: la hoja aparece sin desplazarse ni escalar (H9). */
.hoja-enter-active,
.hoja-leave-active {
  transition: background-color 320ms var(--ease-suave);
}
.hoja-enter-active .hoja-panel,
.hoja-leave-active .hoja-panel {
  transition:
    transform 320ms var(--ease-suave),
    opacity 320ms var(--ease-suave);
}
/* Salir es más corto que entrar: quien cierra ya terminó con la hoja. */
.hoja-leave-active,
.hoja-leave-active .hoja-panel {
  transition-duration: 220ms;
}
.hoja-enter-from,
.hoja-leave-to {
  background-color: transparent;
}
.hoja-enter-from .hoja-panel,
.hoja-leave-to .hoja-panel {
  transform: translateY(100%);
}
@media (width >= 40rem) {
  .hoja-enter-from .hoja-panel,
  .hoja-leave-to .hoja-panel {
    transform: scale(0.96);
    opacity: 0;
  }
}
</style>
