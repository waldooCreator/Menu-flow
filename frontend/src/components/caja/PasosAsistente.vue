<script setup>
/** Indicador de pasos: todos visibles, el actual marcado con aria-current. */
defineProps({
  pasos: { type: Array, required: true },   // nombres
  actual: { type: Number, required: true }, // desde 1
  etiqueta: { type: String, required: true },
});
</script>

<template>
  <ol
    :aria-label="etiqueta"
    class="mb-6 grid gap-2"
    :style="{ gridTemplateColumns: `repeat(${pasos.length}, minmax(0, 1fr))` }"
  >
    <li
      v-for="(nombre, i) in pasos" :key="nombre"
      :aria-current="i + 1 === actual ? 'step' : undefined"
      class="rounded-2xl px-2 py-2 sm:px-3 sm:py-2.5"
      :class="i + 1 === actual ? 'bg-marca text-white'
        : i + 1 < actual ? 'bg-marca-suave text-marca' : 'bg-lienzo-alt/70 text-ajustes-texto-2'"
    >
      <!-- En el teléfono no cabe "Paso 2 de 4": queda el número con el nombre -->
      <span class="hidden text-[13px] font-bold sm:block">
        {{ i + 1 < actual ? `Paso ${i + 1} · listo` : `Paso ${i + 1} de ${pasos.length}` }}
      </span>
      <span class="block truncate text-[14px] sm:text-[15px] font-semibold">
        <span v-if="pasos.length < 4" class="sm:hidden">{{ i + 1 }}. </span>{{ nombre }}<span v-if="i + 1 < actual" class="sr-only sm:hidden"> (listo)</span>
      </span>
    </li>
  </ol>
</template>
