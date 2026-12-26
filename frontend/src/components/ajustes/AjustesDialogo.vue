<script setup>
/**
 * La pregunta de confirmación («¿Salir sin guardar?»). Una sola para todo el
 * personal: la pinta el marco y la pide quien la necesite con `preguntar()`.
 *
 * Hoja que sube desde abajo en el celular (al alcance del pulgar) y
 * tarjeta centrada en el PC. El foco arranca en la opción que NO pierde
 * nada, Escape equivale a ella, y Tab no se escapa del diálogo. Al cerrar, el
 * foco vuelve a donde estaba.
 *
 * Puede salir encima de una hoja: las teclas que atiende no siguen de largo,
 * o un solo Escape cerraría las dos.
 */
import { nextTick, onBeforeUnmount, ref, watch } from "vue";
import { dialogo } from "../../lib/ajustes";
import { bloquearScroll, liberarScroll } from "../../lib/bloqueoScroll";
import { abrirCapa } from "../../lib/capas";

const hoja = ref(null);
const seguro = ref(null);

let volverA = null;
let capa = null;

watch(dialogo, async (d, antes) => {
  if (d && !antes) {
    volverA = document.activeElement;
    bloquearScroll();
    capa = abrirCapa(() => dialogo.value?.responder(false));
  }
  if (!d) {
    if (antes) {
      liberarScroll();
      capa?.quitar();
    }
    if (volverA?.isConnected) volverA.focus({ preventScroll: true });
    volverA = null;
    return;
  }
  await nextTick();
  seguro.value?.focus();
});

// Si la pantalla se va con la pregunta puesta, no queda la página bloqueada.
onBeforeUnmount(() => dialogo.value?.responder(false));

function teclado(evento) {
  if (!dialogo.value) return;
  if (evento.key === "Escape" || evento.key === "Tab") evento.stopPropagation();
  if (evento.key === "Escape") {
    evento.preventDefault();
    dialogo.value.responder(false);
    return;
  }
  if (evento.key !== "Tab") return;
  const botones = [...(hoja.value?.querySelectorAll("button") ?? [])];
  if (!botones.length) return;
  const primero = botones[0];
  const ultimo = botones.at(-1);
  if (evento.shiftKey && document.activeElement === primero) {
    evento.preventDefault();
    ultimo.focus();
  } else if (!evento.shiftKey && document.activeElement === ultimo) {
    evento.preventDefault();
    primero.focus();
  }
}
</script>

<template>
  <Teleport to="body">
    <Transition name="aj-dialogo">
      <div
        v-if="dialogo"
        class="aj-raiz fixed inset-0 z-[70] flex items-end justify-center bg-[rgb(20_24_20/0.32)] p-4 font-ajustes text-panel-tinta sm:items-center"
        @click.self="dialogo.responder(false)"
        @keydown="teclado"
      >
        <div
          ref="hoja"
          role="alertdialog" aria-modal="true" aria-labelledby="aj-dialogo-titulo" aria-describedby="aj-dialogo-texto"
          class="aj-hoja w-full max-w-[26rem] rounded-[22px] bg-white p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-[0_20px_60px_rgb(0_0_0/0.25)] sm:p-6"
        >
          <h2 id="aj-dialogo-titulo" class="text-[20px] leading-tight font-extrabold tracking-[-0.01em] break-words">{{ dialogo.titulo }}</h2>
          <p id="aj-dialogo-texto" class="mt-2 text-[15px] leading-normal text-ajustes-texto-2">{{ dialogo.texto }}</p>
          <div class="mt-5 flex flex-col-reverse gap-2 sm:flex-row">
            <button ref="seguro" type="button" class="aj-boton-suave min-h-12 flex-1" @click="dialogo.responder(false)">{{ dialogo.cancelar }}</button>
            <button
              type="button" class="min-h-12 flex-1" :class="dialogo.peligro ? 'aj-boton-peligro' : 'aj-boton'"
              @click="dialogo.responder(true)"
            >{{ dialogo.aceptar }}</button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>
