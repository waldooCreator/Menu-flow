<script setup>
/**
 * Interruptor sí/no al estilo de Ajustes (SPEC-027 §7). Es un
 * `<button role="switch">`: se maneja con Tab y Espacio o Enter, y el lector
 * de pantalla oye su nombre y si está encendido.
 *
 * Solo cambia su `v-model`; guardar le toca a quien lo usa (en Ajustes, la
 * barra «Guardar cambios»). La perilla se mueve con el resorte, y el estado
 * también va en palabras — «Sí» / «No» — para quien no distingue el color.
 * Los atributos que no son props (`id`, `aria-describedby`…) van al botón.
 */
const encendido = defineModel({ type: Boolean, default: false });

defineProps({
  etiqueta: { type: String, required: true },
});
</script>

<template>
  <button
    type="button" role="switch"
    :aria-checked="encendido ? 'true' : 'false'"
    :aria-label="etiqueta"
    class="aj-pulsa inline-flex min-h-11 items-center gap-2.5 rounded-full pl-1"
    @click="encendido = !encendido"
  >
    <span
      aria-hidden="true"
      class="w-6 text-right text-[14px] font-bold"
      :class="encendido ? 'text-panel-marca' : 'text-ajustes-texto-3'"
    >{{ encendido ? "Sí" : "No" }}</span>
    <span
      class="flex h-[31px] w-[51px] shrink-0 items-center rounded-full p-[2px] transition-colors duration-[220ms]"
      :class="encendido ? 'bg-panel-marca' : 'bg-ajustes-apagado'"
    >
      <span
        class="block size-[27px] rounded-full bg-white shadow-[0_2px_6px_rgb(0_0_0/0.2)] transition-transform duration-[320ms] ease-resorte"
        :class="encendido ? 'translate-x-5' : 'translate-x-0'"
      />
    </span>
  </button>
</template>
