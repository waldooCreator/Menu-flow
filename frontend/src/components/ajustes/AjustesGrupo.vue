<script setup>
/**
 * Un grupo de Ajustes (SPEC-027 §7, listas agrupadas): título, una frase de
 * ayuda y la tarjeta blanca redondeada con sus filas separadas por una línea
 * fina. Con `sinTarjeta`, el contenido va suelto (fichas, cuadrícula de
 * tarjetas) y el grupo solo aporta el encabezado.
 *
 * El botón del grupo (slot `accion`) va en la línea del título, a la derecha,
 * también en el celular: debajo de la ayuda parecía suelto, sin dueño.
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
    <div v-if="titulo || ayuda || $slots.accion" class="mb-2.5 pl-1">
      <div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1" :class="{ 'min-h-11': $slots.accion }">
        <h3 v-if="titulo" :id="idTitulo" class="min-w-0 flex-1 basis-32 text-[18px] leading-tight font-extrabold tracking-[-0.01em] break-words">{{ titulo }}</h3>
        <slot name="accion" />
      </div>
      <p v-if="ayuda" class="mt-1 max-w-[42rem] pr-1 text-[14px] leading-snug text-ajustes-texto-3">{{ ayuda }}</p>
    </div>
    <slot v-if="sinTarjeta" />
    <div v-else class="divide-y divide-ajustes-separador overflow-hidden rounded-grupo bg-white shadow-grupo">
      <slot />
    </div>
  </section>
</template>
