<script setup>
/**
 * Mientras carga: la forma de lo que viene, en su sitio, y no un «Cargando…»
 * en la mitad que después empuja todo. Las clases que reciba acomodan las
 * piezas (una rejilla, columnas…); sin nada, van una debajo de otra.
 */
defineProps({
  que: { type: String, required: true }, // «las cuentas»: lo oye el lector de pantalla
  piezas: { type: Number, default: 4 },
  alto: { type: String, default: "4.75rem" },
});
</script>

<template>
  <div role="status" class="grid gap-2.5">
    <span class="sr-only">Cargando {{ que }}…</span>
    <div v-for="n in piezas" :key="n" aria-hidden="true" class="animate-pulse rounded-grupo bg-white/75 shadow-grupo" :style="{ height: alto }"></div>
  </div>
</template>
