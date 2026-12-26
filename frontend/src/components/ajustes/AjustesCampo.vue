<script setup>
/**
 * El control de un parámetro del sitio, según su tipo real del modelo
 * (`configuracion.Parametro`: texto, color, número, imagen, sí/no) y las
 * pistas de `PISTAS` (sufijo, teclado, lista cerrada, texto largo).
 *
 * No guarda nada: emite `cambiar` con el valor nuevo, o `archivo` con la
 * imagen elegida, y la sección lo pone en su borrador.
 */
import { computed } from "vue";
import { PISTAS, esSi } from "../../lib/ajustes";
import AjustesInterruptor from "./AjustesInterruptor.vue";

const props = defineProps({
  parametro: { type: Object, required: true },
  valor: { type: String, default: "" },
  // URL de la imagen pendiente (aún sin subir) o la que ya está en el sitio.
  imagen: { type: String, default: "" },
  archivoPendiente: { type: Object, default: null },
  id: { type: String, required: true },
  describe: { type: String, default: undefined },
  invalido: { type: Boolean, default: false },
});
const emit = defineEmits(["cambiar", "archivo"]);

const pista = computed(() => PISTAS[props.parametro.clave] ?? {});
const tipo = computed(() => {
  if (pista.value.opciones) return "opciones";
  if (props.parametro.tipo === "texto" && pista.value.largo) return "largo";
  return props.parametro.tipo;
});
const etiqueta = computed(() => pista.value.etiqueta ?? props.parametro.etiqueta);

/** El selector de color solo acepta #rrggbb; con otra cosa, muestra negro. */
const hex = computed(() => (/^#[0-9a-f]{6}$/i.test(props.valor) ? props.valor : "#000000"));

function escribir(evento) {
  const v = evento.target.value;
  emit("cambiar", pista.value.mayusculas ? v.toUpperCase() : v);
}

function elegirArchivo(evento) {
  const archivo = evento.target.files?.[0] ?? null;
  evento.target.value = "";
  if (archivo) emit("archivo", archivo);
}
</script>

<template>
  <!-- Sí / No -->
  <AjustesInterruptor
    v-if="tipo === 'booleano'"
    :id="id"
    :model-value="esSi(valor)"
    :etiqueta="etiqueta"
    :aria-describedby="describe"
    @update:model-value="emit('cambiar', $event ? 'si' : 'no')"
  />

  <!-- Color: la muestra para elegir a ojo y el código para pegarlo exacto -->
  <div v-else-if="tipo === 'color'" class="flex items-center gap-2.5">
    <span class="relative size-11 shrink-0 overflow-hidden rounded-full shadow-[0_0_0_1px_rgb(0_0_0/0.12)]" :style="{ background: hex }">
      <input
        :id="id" type="color" :value="hex" :aria-label="`${etiqueta}: elegir color`"
        :aria-describedby="describe"
        class="absolute inset-0 size-full cursor-pointer opacity-0"
        @input="emit('cambiar', $event.target.value.toUpperCase())"
      />
    </span>
    <input
      :value="valor" type="text" spellcheck="false" maxlength="9" autocomplete="off"
      :aria-label="`${etiqueta}: código del color`" :aria-invalid="invalido ? 'true' : undefined"
      class="aj-campo max-w-[9.5rem] font-mono uppercase"
      @input="escribir"
    />
  </div>

  <!-- Imagen: se elige ahora y se sube al guardar -->
  <div v-else-if="tipo === 'imagen'" class="flex flex-wrap items-center gap-3">
    <img
      v-if="imagen" :src="imagen" alt=""
      class="h-14 w-20 shrink-0 rounded-[10px] bg-ajustes-chip object-cover shadow-[0_0_0_1px_rgb(0_0_0/0.06)]"
    />
    <div v-else class="grid h-14 w-20 shrink-0 place-items-center rounded-[10px] bg-ajustes-chip text-[12px] font-semibold text-ajustes-texto-3">Sin imagen</div>
    <div class="min-w-0 flex-1">
      <label class="aj-boton-suave relative overflow-hidden px-4 focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-panel-marca/45">
        {{ imagen ? "Cambiar imagen…" : "Elegir imagen…" }}
        <input
          :id="id" type="file" accept="image/*" :aria-describedby="describe"
          class="absolute inset-0 cursor-pointer opacity-0"
          @change="elegirArchivo"
        />
      </label>
      <p v-if="archivoPendiente" class="mt-1 truncate text-[13px] font-semibold text-ajustes-pendiente">
        {{ archivoPendiente.name }} — se sube al guardar
      </p>
    </div>
  </div>

  <!-- Lista cerrada -->
  <select
    v-else-if="tipo === 'opciones'"
    :id="id" :value="valor" :aria-describedby="describe" :aria-invalid="invalido ? 'true' : undefined"
    class="aj-campo"
    @change="emit('cambiar', $event.target.value)"
  >
    <option v-for="[v, texto] in pista.opciones" :key="v" :value="v">{{ texto }}</option>
  </select>

  <!-- Texto largo -->
  <textarea
    v-else-if="tipo === 'largo'"
    :id="id" :value="valor" rows="3" :aria-describedby="describe" :aria-invalid="invalido ? 'true' : undefined"
    class="aj-campo"
    @input="escribir"
  />

  <!-- Texto o número -->
  <div v-else class="flex items-center gap-2" :class="{ 'max-w-[14rem]': pista.corto }">
    <input
      :id="id" :value="valor"
      :type="pista.tipo ?? 'text'"
      :inputmode="pista.teclado ?? (parametro.tipo === 'numero' ? 'decimal' : undefined)"
      :aria-describedby="describe" :aria-invalid="invalido ? 'true' : undefined"
      class="aj-campo"
      :class="{ 'text-right font-bold tabular-nums': pista.sufijo || parametro.tipo === 'numero' }"
      @input="escribir"
    />
    <span v-if="pista.sufijo" class="shrink-0 font-bold text-ajustes-texto-3">{{ pista.sufijo }}</span>
  </div>
</template>
