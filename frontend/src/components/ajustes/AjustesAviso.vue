<script setup>
/**
 * Aviso breve de Ajustes («Nequi agregado», «No se pudo cambiar»). Sale abajo,
 * cerca del dedo que acaba de tocar, y por encima de las hojas: un error que
 * queda detrás de la hoja abierta es un error que nadie ve. Arriba no, que es
 * donde salen los llamados de las mesas.
 *
 * Con cambios sin guardar, abajo está la barra de «Guardar cambios»: el aviso
 * sube para no taparla. La región de estado existe siempre, aunque esté
 * vacía, para que el lector de pantalla anuncie cada aviso.
 */
import { computed } from "vue";
import { cambiosPorSeccion } from "../../lib/ajustes";

defineProps({
  mensaje: { type: Object, default: null }, // { texto, error }
});

const hayBarra = computed(() => Object.keys(cambiosPorSeccion).length > 0);
</script>

<template>
  <Teleport to="body">
    <div
      role="status" aria-live="polite"
      class="aj-raiz pointer-events-none fixed inset-x-4 z-[66] flex justify-center font-ajustes antialiased"
      :class="hayBarra ? 'bottom-[calc(8.5rem+env(safe-area-inset-bottom))]' : 'bottom-[calc(1.25rem+env(safe-area-inset-bottom))]'"
    >
      <Transition name="aj-barra">
        <p
          v-if="mensaje"
          class="flex max-w-md items-start gap-2.5 rounded-[16px] bg-white px-4 py-3 text-[15px] leading-snug font-bold shadow-flotante"
          :class="mensaje.error ? 'text-alerta' : 'text-panel-marca'"
        >
          <svg class="mt-0.5 size-[18px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path :d="mensaje.error ? 'M12 8v5M12 16.5h.01M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z' : 'M5 12l5 5L20 7'" />
          </svg>
          <span>{{ mensaje.texto }}</span>
        </p>
      </Transition>
    </div>
  </Teleport>
</template>
