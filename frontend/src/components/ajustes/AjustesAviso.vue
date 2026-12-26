<script setup>
/**
 * Aviso breve de Ajustes («Nequi agregado», «No se pudo cambiar»). Flota
 * arriba, bajo la cabecera, y no al pie: abajo vive la barra de «Guardar
 * cambios» y los dos se taparían. La región de estado existe siempre,
 * aunque esté vacía, para que el lector de pantalla anuncie cada aviso.
 */
defineProps({
  mensaje: { type: Object, default: null }, // { texto, error }
});
</script>

<template>
  <div
    role="status" aria-live="polite"
    class="pointer-events-none fixed inset-x-4 top-[calc(var(--aj-cabecera,4.5rem)+0.75rem)] z-40 flex justify-center md:justify-end"
  >
    <Transition name="aj-barra">
      <p
        v-if="mensaje"
        class="aj-vidrio pointer-events-auto flex max-w-md items-start gap-2.5 rounded-[14px] px-4 py-3 text-[15px] leading-snug font-bold shadow-flotante"
        :class="mensaje.error ? 'text-alerta' : 'text-panel-marca'"
      >
        <svg class="mt-0.5 size-[18px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path :d="mensaje.error ? 'M12 8v5M12 16.5h.01M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z' : 'M5 12l5 5L20 7'" />
        </svg>
        <span>{{ mensaje.texto }}</span>
      </p>
    </Transition>
  </div>
</template>
