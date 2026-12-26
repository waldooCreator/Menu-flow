<script setup>
/**
 * Estado vacío de Ajustes: el cuadrito de la sección en grande, una
 * etiqueta y lo que va a haber aquí. Sirve para «Próximamente» y para una
 * lista que todavía no tiene nada.
 */
defineProps({
  icono: { type: String, default: "" },
  tono: { type: Array, default: () => ["#F0F0EB", "#5F625C"] },
  etiqueta: { type: String, default: "" },
  titulo: { type: String, required: true },
  texto: { type: String, default: "" },
});
</script>

<template>
  <div class="flex flex-col items-center rounded-grupo bg-white px-6 py-12 text-center shadow-grupo sm:py-16">
    <span v-if="icono" class="grid size-16 place-items-center rounded-[18px]" :style="{ background: tono[0], color: tono[1] }" aria-hidden="true">
      <svg class="size-8" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path :d="icono" /></svg>
    </span>
    <span v-if="etiqueta" class="mt-5 rounded-full bg-ajustes-chip px-3 py-1 text-[12px] font-bold tracking-[0.06em] text-ajustes-texto-2 uppercase">{{ etiqueta }}</span>
    <p class="mt-3 text-[20px] font-extrabold tracking-[-0.01em]">{{ titulo }}</p>
    <p v-if="texto" class="mt-2 max-w-[30rem] text-[15px] leading-normal text-ajustes-texto-2">{{ texto }}</p>
    <slot />
  </div>
</template>
