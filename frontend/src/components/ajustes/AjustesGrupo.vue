<script setup>
/**
 * Un grupo de Ajustes (SPEC-027 §7, listas agrupadas): título, una frase de
 * ayuda y la tarjeta blanca redondeada con sus filas separadas por una línea
 * fina. Con `sinTarjeta`, el contenido va suelto (fichas, cuadrícula de
 * tarjetas) y el grupo solo aporta el encabezado.
 */
import { useId } from "vue";

defineProps({
  titulo: { type: String, default: "" },
  ayuda: { type: String, default: "" },
  sinTarjeta: { type: Boolean, default: false },
});

const idTitulo = useId();
</script>

<template>
  <section :aria-labelledby="titulo ? idTitulo : undefined" class="min-w-0">
    <div v-if="titulo || ayuda || $slots.accion" class="mb-2.5 flex flex-wrap items-end justify-between gap-x-3 gap-y-1 px-1">
      <div class="min-w-0 flex-1 basis-60">
        <h3 v-if="titulo" :id="idTitulo" class="text-[17px] leading-tight font-extrabold tracking-[-0.01em]">{{ titulo }}</h3>
        <p v-if="ayuda" class="mt-1 max-w-[42rem] text-[14px] leading-snug text-ajustes-texto-3">{{ ayuda }}</p>
      </div>
      <slot name="accion" />
    </div>
    <slot v-if="sinTarjeta" />
    <div v-else class="divide-y divide-ajustes-separador overflow-hidden rounded-grupo bg-white shadow-grupo">
      <slot />
    </div>
  </section>
</template>
