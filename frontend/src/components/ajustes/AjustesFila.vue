<script setup>
/**
 * Una fila de Ajustes: «etiqueta y ayuda | control». En dos columnas cuando
 * la tarjeta es ancha y en una cuando no — se mide la tarjeta, no la
 * pantalla (consulta de contenedor), porque en una tablet con la barra
 * lateral abierta el contenido es angosto aunque la pantalla no lo sea.
 *
 * `enLinea` deja el control a la derecha siempre, también en el celular:
 * un interruptor o un número corto caben junto a su nombre y así la lista
 * se recorre sin saltos.
 *
 * El slot recibe `describe`: los id de la ayuda y del error, para que el
 * lector de pantalla los lea al llegar al control.
 */
import { computed, useId } from "vue";

const props = defineProps({
  etiqueta: { type: String, required: true },
  ayuda: { type: String, default: "" },
  para: { type: String, default: "" },
  error: { type: String, default: "" },
  // Algo que conviene saber pero no impide guardar (un color que no se lee).
  aviso: { type: String, default: "" },
  enLinea: { type: Boolean, default: false },
});

const base = useId();
const idAyuda = `${base}-ayuda`;
const idError = `${base}-error`;
const idAviso = `${base}-aviso`;
const describe = computed(() => [
  props.ayuda ? idAyuda : null,
  props.error ? idError : null,
  props.aviso ? idAviso : null,
].filter(Boolean).join(" ") || undefined);
</script>

<template>
  <div data-fila class="@container min-h-14 px-4 py-3 sm:px-5">
    <div
      class="gap-x-8 gap-y-2"
      :class="enLinea
        ? 'flex items-center justify-between'
        : 'grid items-center @lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]'"
    >
      <div class="min-w-0" :class="{ 'flex-1': enLinea }">
        <!-- Un sí/no no se ata al texto: tocar el nombre mientras se lee la
             ayuda no debe cambiar nada (SPEC-026). -->
        <label v-if="para" :for="para" class="block text-[15px] leading-snug font-bold">{{ etiqueta }}</label>
        <p v-else class="text-[15px] leading-snug font-bold">{{ etiqueta }}</p>
        <p v-if="ayuda" :id="idAyuda" class="mt-0.5 text-[13px] leading-snug text-ajustes-texto-3">{{ ayuda }}</p>
      </div>
      <div class="min-w-0" :class="enLinea ? 'shrink-0' : ''">
        <slot :describe="describe" :invalido="!!error" />
      </div>
    </div>
    <!-- El error en palabras y junto a su campo, no solo en rojo. -->
    <p v-if="error" :id="idError" class="mt-2 flex items-start gap-1.5 text-[13px] font-semibold text-alerta">
      <svg class="mt-px size-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M12 8v5M12 16.5h.01M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z" /></svg>
      <span>No se guardó: {{ error }}</span>
    </p>
    <p v-if="aviso" :id="idAviso" class="mt-2 rounded-[10px] bg-[#FFF1D6] px-3 py-2 text-[13px] leading-snug font-semibold text-[#6B4600]">{{ aviso }}</p>
  </div>
</template>
