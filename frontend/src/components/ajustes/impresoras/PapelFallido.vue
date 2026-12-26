<script setup>
/**
 * Un papel que no salió: qué era, por qué, y las tres salidas (SPEC-028
 * §A7). «Mandar a otra» abre ahí mismo la lista de impresoras.
 */
import { computed, ref } from "vue";
import { haceCuanto, motivoSencillo, nombrePapel } from "../../../lib/impresoras";

const props = defineProps({
  trabajo: { type: Object, required: true },
  impresoras: { type: Array, required: true },
  ahora: { type: Number, required: true },
  ocupado: { type: Boolean, default: false },
});
const emit = defineEmits(["reintentar", "descartar"]);

const escogiendo = ref(false);
const otra = ref("");

/** «Comanda · Mesa 7», sin repetir la palabra si el título ya la trae. */
const nombre = computed(() => {
  const papel = nombrePapel(props.trabajo.papel);
  const titulo = props.trabajo.titulo ?? "";
  if (!titulo) return papel;
  return titulo.toLowerCase().includes(papel.toLowerCase()) ? titulo : `${papel} · ${titulo}`;
});
const impresora = computed(() => props.impresoras.find((i) => i.id === props.trabajo.impresora)?.nombre ?? "");
const otras = computed(() => props.impresoras.filter((i) => i.activa && i.id !== props.trabajo.impresora));

function mandarAOtra() {
  if (!otra.value) return;
  emit("reintentar", otra.value);
  escogiendo.value = false;
}
</script>

<template>
  <div class="@container px-4 py-3.5 sm:px-5">
    <div class="grid gap-x-5 gap-y-2.5 @2xl:grid-cols-[minmax(0,1fr)_auto] @2xl:items-center">
      <div class="min-w-0">
        <p class="text-[16px] leading-snug font-extrabold break-words">{{ nombre }}</p>
        <p class="mt-0.5 text-[14px] leading-snug font-semibold text-alerta">{{ motivoSencillo(trabajo.error) }}</p>
        <p class="mt-0.5 text-[13px] text-ajustes-texto-3">
          <template v-if="impresora">Iba para «{{ impresora }}» · </template>{{ haceCuanto(trabajo.creado, ahora) }}
        </p>
      </div>

      <form v-if="escogiendo" class="flex flex-wrap gap-2" @submit.prevent="mandarAOtra">
        <select v-model="otra" aria-label="Mandar a la impresora" class="aj-campo min-w-0 flex-1 basis-48 font-semibold">
          <option value="" disabled>¿A cuál?</option>
          <option v-for="i in otras" :key="i.id" :value="i.id">{{ i.nombre }}</option>
        </select>
        <button type="submit" class="aj-boton" :disabled="!otra || ocupado">Mandar</button>
        <button type="button" class="aj-boton-claro px-3" @click="escogiendo = false">Cancelar</button>
      </form>
      <div v-else class="flex flex-wrap gap-1">
        <button type="button" class="aj-boton-suave px-3 text-[14px]" :disabled="ocupado" @click="emit('reintentar', null)">Reintentar</button>
        <button v-if="otras.length" type="button" class="aj-boton-claro px-2.5 text-[14px]" :disabled="ocupado" @click="escogiendo = true">Mandar a otra</button>
        <button type="button" class="aj-boton-claro px-2.5 text-[14px]" :disabled="ocupado" @click="emit('descartar')">Descartar</button>
      </div>
    </div>
  </div>
</template>
