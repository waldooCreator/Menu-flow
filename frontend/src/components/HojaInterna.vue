<script>
// Las hojas abiertas, la de encima al final. Del módulo: una confirmación se
// abre sobre otra hoja, y Escape solo puede cerrar la de arriba.
const pila = [];
</script>

<script setup>
/**
 * La hoja de las pantallas del personal: sube desde abajo en el teléfono, al
 * alcance del pulgar, y es una tarjeta centrada desde tablet (con `abajo` se
 * queda abajo también ahí, como la de la mesa en el Salón).
 *
 * Existe para que todas se porten igual, que antes cada una lo hacía a medias:
 * - se cierra con la ×, tocando afuera, con Escape o arrastrándola hacia abajo;
 * - el foco entra al abrir, no se escapa con Tab y vuelve a donde estaba;
 * - la página de atrás no se desplaza mientras tanto.
 *
 * No es un `<dialog>` nativo a propósito: los avisos de llamado flotan por
 * encima de las hojas, y uno abierto con `showModal()` los taparía.
 *
 * Quien la usa decide qué hacer con `cerrar` (p. ej. preguntar antes de
 * perder cambios): la hoja nunca se cierra sola.
 */
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { bloquearScroll, liberarScroll } from "../lib/bloqueoScroll";

const props = defineProps({
  abierta: { type: Boolean, required: true },
  titulo: { type: String, required: true },
  detalle: { type: String, default: "" },
  ancho: { type: String, default: "sm:max-w-md" },
  abajo: { type: Boolean, default: false },
  // Fondo gris: para las hojas que llevan tarjetas blancas adentro.
  gris: { type: Boolean, default: false },
});
const emit = defineEmits(["cerrar"]);

const hoja = ref(null);
const id = useId();
let volverA = null;
let activa = false;

function activar() {
  if (activa) return;
  activa = true;
  volverA = document.activeElement;
  pila.push(id);
  bloquearScroll();
  document.addEventListener("keydown", teclado);
  // Al contenedor y no al primer botón: un Enter que venía en camino no debe
  // responder por nadie, y en el teléfono no abre el teclado.
  nextTick(() => hoja.value?.focus({ preventScroll: true }));
}

function desactivar() {
  if (!activa) return;
  activa = false;
  pila.splice(pila.indexOf(id), 1);
  liberarScroll();
  document.removeEventListener("keydown", teclado);
  if (volverA?.isConnected) volverA.focus({ preventScroll: true });
  volverA = null;
}

watch(() => props.abierta, (si) => (si ? activar() : desactivar()), { immediate: true });
onBeforeUnmount(desactivar);

const ENFOCABLES = "a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled)";

function teclado(e) {
  // La alerta de llamado es un <dialog> por encima de todo: su teclado es suyo.
  if (pila.at(-1) !== id || document.querySelector("dialog[open]")) return;
  if (e.key === "Escape") {
    e.preventDefault();
    emit("cerrar");
    return;
  }
  if (e.key !== "Tab" || !hoja.value) return;
  const lista = [...hoja.value.querySelectorAll(ENFOCABLES)].filter((el) => el.offsetParent !== null);
  if (!lista.length) return e.preventDefault();
  const fuera = !hoja.value.contains(document.activeElement);
  if (e.shiftKey && (fuera || document.activeElement === lista[0] || document.activeElement === hoja.value)) {
    e.preventDefault();
    lista.at(-1).focus();
  } else if (!e.shiftKey && (fuera || document.activeElement === lista.at(-1))) {
    e.preventDefault();
    lista[0].focus();
  }
}

/* --- Arrastrar hacia abajo para cerrar ------------------------------------ */

const corrida = ref(0);
const arrastrando = ref(false);
let inicio = null; // { y, puntos: [{ y, t }] }

function alBajar(e) {
  if (e.pointerType === "mouse" || e.target.closest("button, a, input, select")) return;
  inicio = { y: e.clientY, puntos: [{ y: e.clientY, t: e.timeStamp }] };
  e.currentTarget.setPointerCapture(e.pointerId);
}

function alMover(e) {
  if (!inicio) return;
  const d = e.clientY - inicio.y;
  if (!arrastrando.value && Math.abs(d) < 6) return;
  arrastrando.value = true;
  inicio.puntos.push({ y: e.clientY, t: e.timeStamp });
  if (inicio.puntos.length > 5) inicio.puntos.shift();
  // Hacia arriba no hay a dónde ir: cede un poco y resiste.
  corrida.value = d > 0 ? d : (d * 60 * 0.55) / (60 + 0.55 * Math.abs(d));
}

function alSoltar(e) {
  if (!inicio) return;
  const [a] = inicio.puntos;
  const v = (e.clientY - a.y) / Math.max(1, e.timeStamp - a.t); // px/ms
  // A dónde iba el gesto, no dónde quedó: un golpe corto y rápido también cierra.
  const destino = corrida.value + v * 180;
  const alto = hoja.value?.offsetHeight ?? 400;
  const cierra = arrastrando.value && e.type === "pointerup" && v >= 0 && destino > Math.min(160, alto * 0.35);
  inicio = null;
  arrastrando.value = false;
  corrida.value = 0;
  if (cierra) emit("cerrar");
}
</script>

<template>
  <Transition name="in-hoja">
    <div
      v-if="abierta"
      class="fixed inset-0 z-50 flex items-end justify-center bg-[rgb(20_24_20/0.36)]"
      :class="{ 'sm:items-center sm:p-4': !abajo }"
      @click.self="emit('cerrar')"
    >
      <div
        ref="hoja" role="dialog" aria-modal="true" :aria-labelledby="`${id}-t`" tabindex="-1"
        class="in-hoja flex max-h-[min(90dvh,calc(100dvh-var(--marco-cabecera)-var(--avisos-llamado,0px)-0.5rem))] w-full flex-col overflow-hidden rounded-t-3xl text-panel-tinta shadow-[0_-10px_40px_rgb(0_0_0/0.2)] outline-none"
        :class="[ancho, gris ? 'bg-ajustes-fondo' : 'bg-white', abajo ? 'in-hoja--abajo' : 'sm:rounded-3xl']"
        :style="arrastrando ? { transform: `translateY(${corrida}px)`, transition: 'none' } : undefined"
      >
        <header
          class="shrink-0 touch-none px-5 pt-2.5 pb-3"
          @pointerdown="alBajar" @pointermove="alMover" @pointerup="alSoltar" @pointercancel="alSoltar"
        >
          <div class="mx-auto mb-2 h-[5px] w-10 rounded-full bg-black/20" :class="{ 'sm:invisible': !abajo }" aria-hidden="true"></div>
          <div class="flex items-start gap-3">
            <div class="min-w-0 flex-1 pt-1.5">
              <h2 :id="`${id}-t`" class="text-[24px] leading-tight font-extrabold tracking-[-0.02em] break-words">
                <slot name="titulo">{{ titulo }}</slot>
              </h2>
              <p v-if="detalle || $slots.detalle" class="mt-1 text-[15px] leading-snug text-ajustes-texto-2">
                <slot name="detalle">{{ detalle }}</slot>
              </p>
            </div>
            <slot name="estado" />
            <button
              type="button" aria-label="Cerrar" @click="emit('cerrar')"
              class="aj-pulsa -mr-1 grid size-11 shrink-0 place-items-center rounded-full bg-black/6 text-ajustes-texto-2"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
            </button>
          </div>
        </header>

        <div
          class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pt-1"
          :class="$slots.pie ? 'pb-4' : 'pb-[calc(1.25rem+env(safe-area-inset-bottom))]'"
        ><slot /></div>

        <footer
          v-if="$slots.pie"
          class="shrink-0 border-t border-ajustes-borde bg-white px-5 pt-3.5 pb-[calc(1rem+env(safe-area-inset-bottom))]"
        ><slot name="pie" /></footer>
      </div>
    </div>
  </Transition>
</template>
