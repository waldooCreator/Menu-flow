<script setup>
/**
 * El marco de las hojas del cliente que no llevan foto: el carrito y «¿Qué
 * necesita?». Sube desde abajo en el teléfono y es un panel centrado desde
 * `sm`. La de un plato es `HojaDetalle`, con la foto de cabecera.
 *
 * Es un <dialog> nativo por lo mismo que aquella: foco contenido, fondo inerte,
 * Escape, y en Android el botón atrás la cierra en vez de sacar al cliente de
 * la carta. Quien la usa la monta con `v-if` dentro de <Transition name="panel">.
 *
 * Cuatro cosas más que pide el teléfono:
 * - Se arrastra hacia abajo desde la cabecera para cerrarla: sigue al dedo y al
 *   soltar decide por el impulso, no solo por dónde quedó.
 * - Con el teclado abierto se acomoda a lo que queda visible y guarda el pie:
 *   el campo que se está llenando nunca queda debajo de un botón.
 * - Devuelve el foco a lo que la abrió.
 * - Aguanta el doble toque de quien va con afán (`frenarDobleToque`).
 */
import { onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from "vue";
import { bloquearScroll, liberarScroll } from "../lib/bloqueoScroll";
import { useDobleToque } from "../lib/dobleToque";

const props = defineProps({
  // El id del título: le da a la hoja su nombre para el lector de pantalla.
  tituloId: { type: String, required: true },
  ancho: { type: String, default: "640px" },
  // En qué paso va: cambia cuando un botón deja otro distinto en el mismo lugar.
  paso: { type: String, default: "" },
});
const emit = defineEmits(["cerrar"]);

const dialogo = useTemplateRef("dialogo");
const panel = useTemplateRef("panel");
const teclado = ref(false);
const visible = ref({}); // tamaño y lugar de la parte visible, con teclado

let quienAbrio = null;

const { frenar: frenarDobleToque, reiniciar } = useDobleToque();
watch(() => props.paso, reiniciar, { flush: "sync" });

function alCancelar(evento) {
  // Los de adentro (un selector de archivos, por ejemplo) no la cierran.
  if (evento.target !== dialogo.value) return;
  evento.preventDefault();
  if (evento.defaultPrevented) emit("cerrar");
}

// Solo cierra si el toque empezó y terminó en el fondo: arrastrar desde el
// panel y soltar afuera, o seleccionar un texto, no.
let empezoEnElFondo = false;
const alPresionarFondo = (e) => { empezoEnElFondo = e.target === dialogo.value; };
function alSoltarFondo(e) {
  if (empezoEnElFondo && e.target === dialogo.value) emit("cerrar");
  empezoEnElFondo = false;
}

/* --- Arrastrar para cerrar --------------------------------------------------- */

const arrastrando = ref(false);
let agarre = 0; // dónde estaba el panel respecto al dedo
let huellas = []; // los últimos puntos, para saber a qué velocidad iba

const alturaActual = () => new DOMMatrix(getComputedStyle(panel.value).transform).m42;
const mover = (y) => panel.value.style.setProperty("--arrastre", `${y}px`);

function empezarArrastre(e) {
  if (!e.isPrimary || e.target.closest("button, a, input, textarea")) return;
  if (window.matchMedia("(width >= 40rem)").matches) return;
  // Desde donde se ve AHORA: se puede volver a agarrar mientras regresa.
  const y = alturaActual();
  e.currentTarget.setPointerCapture(e.pointerId);
  agarre = e.clientY - y;
  huellas = [{ y: e.clientY, t: e.timeStamp }];
  arrastrando.value = true;
  mover(y);
}

function seguirArrastre(e) {
  if (!arrastrando.value) return;
  const y = e.clientY - agarre;
  // Hacia arriba no hay más: cede un poco, como un resorte.
  mover(y >= 0 ? y : (y * 40) / (40 - y));
  huellas = [...huellas.slice(-4), { y: e.clientY, t: e.timeStamp }];
}

function terminarArrastre(e) {
  if (!arrastrando.value) return;
  arrastrando.value = false;
  const [primera] = huellas;
  const ms = e.timeStamp - primera.t;
  const velocidad = ms > 0 ? ((e.clientY - primera.y) / ms) * 1000 : 0;
  const llegaria = e.clientY - agarre + velocidad * 0.099; // se frena solo
  if (e.type === "pointerup" && llegaria > panel.value.offsetHeight * 0.4) emit("cerrar");
  else mover(0);
}

/* --- Teclado ------------------------------------------------------------------- */

function alCambiarLoVisible() {
  const v = window.visualViewport;
  // Con la página ampliada con dos dedos también se achica, y ahí no hay teclado.
  const abierto = v.scale < 1.05 && window.innerHeight - v.height > 140;
  visible.value = abierto ? { height: `${v.height}px`, top: `${v.offsetTop}px`, bottom: "auto" } : {};
  if (abierto && !teclado.value) {
    requestAnimationFrame(() => {
      const campo = document.activeElement;
      if (dialogo.value?.contains(campo)) campo.scrollIntoView({ block: "center" });
    });
  }
  teclado.value = abierto;
}

onMounted(() => {
  quienAbrio = document.activeElement;
  bloquearScroll();
  const el = dialogo.value;
  if (typeof el.showModal === "function") el.showModal();
  else el.setAttribute("open", "");
  window.visualViewport?.addEventListener("resize", alCambiarLoVisible);
  window.visualViewport?.addEventListener("scroll", alCambiarLoVisible);
});

onBeforeUnmount(() => {
  liberarScroll();
  window.visualViewport?.removeEventListener("resize", alCambiarLoVisible);
  window.visualViewport?.removeEventListener("scroll", alCambiarLoVisible);
  // Con la hoja todavía saliendo el fondo es inerte: el foco vuelve después.
  const destino = quienAbrio;
  setTimeout(() => {
    if (destino?.isConnected && document.activeElement === document.body) destino.focus({ preventScroll: true });
  }, 320);
});
</script>

<template>
  <dialog
    ref="dialogo"
    :aria-labelledby="tituloId"
    class="velo fixed inset-0 z-[60] m-0 h-dvh max-h-none w-full max-w-none items-end justify-center overflow-clip border-0 p-0 text-tinta open:flex backdrop:bg-transparent sm:items-center"
    :style="visible"
    @cancel="alCancelar"
    @close.self="emit('cerrar')"
    @click.capture="frenarDobleToque"
    @pointerdown="alPresionarFondo"
    @click="alSoltarFondo"
  >
    <div
      ref="panel"
      class="panel flex max-h-[92%] w-full flex-col overflow-hidden rounded-t-[26px] bg-lienzo sm:max-h-[88%] sm:rounded-[26px]"
      :class="{ 'panel--suelto': arrastrando }"
      :style="{ '--ancho': ancho }"
    >
      <div
        class="asa shrink-0"
        @pointerdown="empezarArrastre"
        @pointermove="seguirArrastre"
        @pointerup="terminarArrastre"
        @pointercancel="terminarArrastre"
      >
        <div class="mx-auto mt-2.5 h-[5px] w-10 rounded-full bg-tinta/25 sm:hidden" aria-hidden="true"></div>
        <slot name="cabecera" />
      </div>

      <div class="min-h-0 flex-1 overflow-y-auto overscroll-contain">
        <slot />
      </div>

      <footer v-if="$slots.pie" v-show="!teclado" class="shrink-0">
        <slot name="pie" />
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
.velo {
  background: color-mix(in srgb, #000 50%, transparent);
}
.asa {
  touch-action: none;
}
.panel {
  transform: translateY(var(--arrastre, 0px));
  /* Sin rebote: la hoja nace pegada al borde, y pasarse dejaría ver un hueco. */
  transition: transform 380ms var(--ease-suave), opacity 200ms ease-out;
  box-shadow: 0 -10px 40px rgb(0 0 0 / 0.2);
}
/* Bajo el dedo no hay transición: se mueve con él. */
.panel--suelto {
  transition: none;
}
@media (width >= 40rem) {
  .panel {
    max-width: var(--ancho);
  }
  .asa {
    touch-action: auto;
  }
}

/* Entra y sale por el mismo camino. Las clases las pone <Transition name="panel">
   de quien la monta. Salir es más corto: quien cierra ya terminó. */
.panel-enter-active,
.panel-leave-active {
  transition: background-color 250ms ease;
}
.panel-leave-active .panel {
  transition: transform 240ms ease-in, opacity 240ms ease-in;
}
.panel-enter-from,
.panel-leave-to {
  background-color: transparent;
}
.panel-enter-from .panel,
.panel-leave-to .panel {
  transform: translateY(100%);
}
@media (width >= 40rem) {
  .panel-enter-from .panel,
  .panel-leave-to .panel {
    transform: scale(0.96);
    opacity: 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .panel-enter-from .panel,
  .panel-leave-to .panel {
    transform: none;
    opacity: 0;
  }
}
</style>
