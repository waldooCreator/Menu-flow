<script setup>
/**
 * Una impresora: cómo está, en palabras, para qué lugares imprime y lo que
 * se puede hacer con ella. Solo avisa lo que se tocó; guardar le toca a la
 * sección.
 */
import { computed } from "vue";
import { estadoImpresora, nombreTamano } from "../../../lib/impresoras";
import AjustesInterruptor from "../AjustesInterruptor.vue";
import EstadoPunto from "./EstadoPunto.vue";

const props = defineProps({
  impresora: { type: Object, required: true },
  puente: { type: Object, default: null },
  lugares: { type: Array, default: () => [] }, // nombres: Cocina, Caja…
  ocupada: { type: Boolean, default: false },
});
const emit = defineEmits(["probar", "editar", "encender", "borrar"]);

const estado = computed(() => estadoImpresora(props.impresora, props.puente));
const conexion = computed(() => (
  props.impresora.conexion === "red" ? `En la red: ${props.impresora.direccion}` : `En el computador: ${props.impresora.cola}`
));
</script>

<template>
  <article class="flex min-w-0 flex-col rounded-grupo bg-white p-4 shadow-grupo sm:p-5" :aria-label="impresora.nombre">
    <div class="flex flex-wrap items-start justify-between gap-x-3 gap-y-1.5">
      <h4 class="min-w-0 text-[18px] leading-tight font-extrabold tracking-[-0.01em] break-words">{{ impresora.nombre }}</h4>
      <EstadoPunto :tono="estado.tono" :texto="estado.texto" />
    </div>
    <p v-if="estado.ayuda" class="mt-1.5 text-[14px] leading-snug" :class="estado.tono === 'mal' ? 'font-semibold text-alerta' : 'text-ajustes-texto-2'">{{ estado.ayuda }}</p>
    <p class="mt-1.5 text-[14px] leading-snug text-ajustes-texto-2">
      <template v-if="lugares.length">Imprime lo de <strong class="text-panel-tinta">{{ lugares.join(", ") }}</strong>.</template>
      <template v-else>Todavía no la usa ningún lugar.</template>
    </p>
    <p class="mt-0.5 text-[13px] leading-snug break-words text-ajustes-texto-3">{{ nombreTamano(impresora.ancho) }} · {{ conexion }}</p>

    <div class="mt-auto pt-3.5">
      <div class="flex items-center justify-between gap-3 border-t border-ajustes-separador pt-2">
        <span class="text-[15px] font-bold">Encendida</span>
        <AjustesInterruptor :model-value="impresora.activa" :etiqueta="`${impresora.nombre}: encendida`" @update:model-value="emit('encender', $event)" />
      </div>
      <div class="mt-2 flex items-center gap-1.5">
        <button type="button" class="aj-boton-suave min-w-0 flex-1 px-3" :disabled="ocupada || !impresora.activa" @click="emit('probar')">Imprimir prueba</button>
        <button type="button" class="aj-boton-claro px-3" @click="emit('editar')">Cambiar</button>
        <button
          type="button" :aria-label="`Borrar la impresora ${impresora.nombre}`" @click="emit('borrar')"
          class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-full text-ajustes-texto-3 hover:bg-alerta/10 hover:text-alerta"
        >
          <svg class="size-[18px]" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" /></svg>
        </button>
      </div>
    </div>
  </article>
</template>
