<script setup>
/**
 * «Escanee el QR de su mesa» (SPEC-029, A). Sale cuando alguien abre la página de
 * una mesa sin haber leído el QR, o cuando la visita se acabó: cobraron,
 * liberaron la mesa o pasó el tiempo. Ofrece lo único que sí puede hacer desde
 * donde esté: pedir a domicilio o mirar la carta.
 */
import { computed } from "vue";
import { useMesaVivaStore } from "../stores/mesaViva";
import HojaInferior from "./HojaInferior.vue";

const emit = defineEmits(["cerrar", "domicilio"]);
const vivo = useMesaVivaStore();

const TEXTOS = {
  visita: {
    titulo: "Escanee el QR de su mesa",
    detalle: "Para pedir en el restaurante, lea con su celular el código que está en la mesa. Si ya pagó, esa visita terminó: escanéelo otra vez para hacer otro pedido.",
  },
  desconocida: {
    titulo: "No reconocemos esta mesa",
    detalle: "El código que leyó no corresponde a ninguna mesa. Avísele a alguien del equipo para poder pedir.",
  },
  llena: {
    titulo: "No pudimos abrir su mesa",
    detalle: "Hay demasiados celulares conectados a esta mesa. Avísele a alguien del equipo.",
  },
};
const texto = computed(() => TEXTOS[vivo.sinPase] ?? TEXTOS.visita);
</script>

<template>
  <HojaInferior titulo-id="sin-pase-titulo" ancho="460px" @cerrar="emit('cerrar')">
    <div class="px-5 pt-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))] text-center sm:px-7 sm:pt-7">
      <span class="mx-auto mb-4 grid size-16 place-items-center rounded-full bg-marca text-lienzo" aria-hidden="true">
        <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M8.500 8.500h2v2h-2zM13.500 8.500h2v2h-2zM8.500 13.500h2v2h-2zM13.500 13.500h2v2h-2z" /></svg>
      </span>
      <h2 id="sin-pase-titulo" class="font-display text-[1.875rem] leading-tight font-light text-balance text-marca">{{ texto.titulo }}</h2>
      <p class="mx-auto mt-2.5 max-w-88 text-[1rem] leading-snug text-(--texto-2)">{{ texto.detalle }}</p>
      <button
        type="button" @click="emit('domicilio')"
        class="mt-6 min-h-13 w-full cursor-pointer rounded-full bg-marca px-4 text-[1rem] font-semibold text-lienzo transition-transform active:scale-[0.98]"
      >Pedir a domicilio</button>
      <button
        type="button" @click="emit('cerrar')"
        class="mt-1.5 min-h-11 w-full cursor-pointer text-[0.9375rem] font-semibold text-marca"
      >Solo ver la carta</button>
    </div>
  </HojaInferior>
</template>
