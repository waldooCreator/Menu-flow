<script setup>
/** Un estado con punto de color y su palabra: nunca solo el color (SPEC-027 §7). */
defineProps({
  tono: { type: String, default: "apagado" }, // bien, mal, espera, apagado
  texto: { type: String, required: true },
});
const CLASES = {
  bien: ["bg-ajustes-suave text-panel-marca", "bg-emerald-600"],
  mal: ["bg-alerta/8 text-alerta", "bg-alerta"],
  espera: ["bg-[#FFF1D6] text-[#7A5000]", "bg-ajustes-pendiente"],
  apagado: ["bg-ajustes-chip text-ajustes-texto-2", "bg-ajustes-apagado"],
};
</script>

<template>
  <span class="inline-flex min-h-7 shrink-0 items-center gap-1.5 rounded-full px-2.5 text-[13px] font-bold whitespace-nowrap" :class="CLASES[tono][0]">
    <span class="size-2 rounded-full" :class="CLASES[tono][1]" aria-hidden="true" />{{ texto }}
  </span>
</template>
