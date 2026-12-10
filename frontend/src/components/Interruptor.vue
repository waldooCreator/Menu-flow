<script setup>
/**
 * Interruptor sí/no que se guarda al tocarlo (SPEC-026, decisión D16 y
 * criterios K1 y K2). Es un `<button role="switch">`: el lector de pantalla
 * oye su nombre y si está encendido, y se maneja con Tab y Espacio o Enter.
 *
 * Solo cambia su `v-model`: guardar, avisar y deshacer si falla le toca a
 * quien lo usa. Mientras `ocupado`, no responde y lo dice con `aria-busy`,
 * pero no se deshabilita: un botón deshabilitado pierde el foco del teclado.
 * Los atributos que no son props (`id`, `aria-describedby`…) van al botón.
 */
const encendido = defineModel({ type: Boolean, default: false });

const props = defineProps({
  etiqueta: { type: String, required: true },
  ocupado: { type: Boolean, default: false },
});

function alternar() {
  if (props.ocupado) return;
  encendido.value = !encendido.value;
}
</script>

<template>
  <button
    type="button" role="switch"
    :aria-checked="encendido ? 'true' : 'false'"
    :aria-label="etiqueta"
    :aria-busy="ocupado ? 'true' : undefined"
    :aria-disabled="ocupado ? 'true' : undefined"
    class="group inline-flex min-h-11 min-w-11 cursor-pointer items-center gap-2.5 rounded-lg px-1 outline-none focus-visible:ring-2 focus-visible:ring-panel-marca aria-busy:cursor-wait"
    @click="alternar"
  >
    <!-- El riel y la perilla: con el fondo apagado al 50 % de la tinta, el
         contorno se distingue del blanco del panel (contraste de 3:1). -->
    <span
      class="flex h-7 w-12 shrink-0 items-center rounded-full p-0.5 transition-colors duration-200 motion-reduce:transition-none group-aria-busy:opacity-60"
      :class="encendido ? 'bg-panel-marca' : 'bg-panel-tinta/50'"
    >
      <span
        class="size-6 rounded-full bg-white shadow-sm transition-transform duration-200 motion-reduce:transition-none"
        :class="encendido ? 'translate-x-5' : 'translate-x-0'"
      />
    </span>
    <!-- El estado también en palabras, para quien no lee el color ni la
         posición. El lector de pantalla ya lo sabe por `aria-checked`. -->
    <span
      aria-hidden="true"
      class="w-6 text-left text-[13px] font-semibold"
      :class="encendido ? 'text-panel-marca' : 'text-panel-tinta/60'"
    >{{ encendido ? "Sí" : "No" }}</span>
  </button>
</template>
