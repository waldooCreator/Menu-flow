<script setup>
/**
 * Una estación y por dónde le llegan los pedidos (SPEC-028, decisión 3):
 * pantalla y papel, solo papel o solo pantalla, y en cuál impresora.
 *
 * La API no guarda el modo: sale de `impresora` y `usa_pantalla`. Por eso
 * «papel» sin impresora escogida no se puede guardar todavía; se queda aquí
 * esperando a que la escojan, y la estación sigue como estaba.
 */
import { computed, ref, useId, watch } from "vue";

const props = defineProps({
  estacion: { type: Object, required: true }, // { id, nombre, impresora, usa_pantalla }
  impresoras: { type: Array, required: true },
});
const emit = defineEmits(["guardar"]);

const MODOS = [
  { v: "ambos", n: "Pantalla y papel" },
  { v: "papel", n: "Solo papel" },
  { v: "pantalla", n: "Solo pantalla" },
];

const base = useId();
const enEspera = ref(null); // modo con papel, a falta de impresora

const guardado = computed(() => {
  if (!props.estacion.impresora) return "pantalla";
  return props.estacion.usa_pantalla ? "ambos" : "papel";
});
const modo = computed(() => enEspera.value ?? guardado.value);
const elegida = computed(() => props.impresoras.find((i) => i.id === props.estacion.impresora) ?? null);

function cambiarModo(nuevo) {
  if (nuevo === "pantalla") {
    enEspera.value = null;
    if (guardado.value !== "pantalla") emit("guardar", { impresora: null, usa_pantalla: true });
    return;
  }
  // Con una sola impresora no hay nada que preguntar.
  const impresora = props.estacion.impresora ?? (props.impresoras.length === 1 ? props.impresoras[0].id : null);
  if (!impresora) {
    enEspera.value = nuevo;
    return;
  }
  enEspera.value = null;
  emit("guardar", { impresora, usa_pantalla: nuevo === "ambos" });
}

function cambiarImpresora(evento) {
  const impresora = Number(evento.target.value) || null;
  if (!impresora) return;
  const usaPantalla = modo.value === "ambos";
  enEspera.value = null;
  emit("guardar", { impresora, usa_pantalla: usaPantalla });
}

watch(() => props.estacion.impresora, () => (enEspera.value = null));
</script>

<template>
  <div class="@container px-4 py-4 sm:px-5">
    <div class="grid items-start gap-x-6 gap-y-3 @2xl:grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)]">
      <h4 :id="`${base}-nombre`" class="min-w-0 text-[16px] leading-snug font-extrabold break-words @2xl:pt-2.5">{{ estacion.nombre }}</h4>
      <div class="grid min-w-0 gap-2.5 @lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div role="radiogroup" :aria-labelledby="`${base}-nombre`" class="grid grid-cols-3 gap-1 rounded-control bg-ajustes-chip p-1">
          <label
            v-for="m in MODOS" :key="m.v"
            class="aj-pulsa grid min-h-11 cursor-pointer place-items-center rounded-[9px] px-1 text-center text-[13px] leading-tight font-bold has-focus-visible:outline-3 has-focus-visible:outline-panel-marca/45"
            :class="modo === m.v ? 'bg-white text-panel-marca shadow-[0_1px_4px_rgb(0_0_0/0.16)]' : 'text-ajustes-texto-2'"
          >
            <input type="radio" class="sr-only" :name="`${base}-modo`" :checked="modo === m.v" @change="cambiarModo(m.v)" />
            {{ m.n }}
          </label>
        </div>
        <select
          v-if="modo !== 'pantalla'"
          :value="estacion.impresora ?? ''" :aria-label="`Impresora de ${estacion.nombre}`" class="aj-campo min-h-[3.25rem]! font-semibold"
          @change="cambiarImpresora"
        >
          <option value="" disabled>Escoja la impresora…</option>
          <option v-for="i in impresoras" :key="i.id" :value="i.id">{{ i.nombre }}{{ i.activa ? "" : " (apagada)" }}</option>
        </select>
      </div>
    </div>
    <p v-if="enEspera" role="status" class="mt-2 text-[13px] font-semibold text-[#7A5000]">Escoja la impresora para guardar este cambio.</p>
    <p v-else-if="elegida && !elegida.activa" class="mt-2 text-[13px] font-semibold text-alerta">
      «{{ elegida.nombre }}» está apagada: por ahora los pedidos salen en la pantalla.
    </p>
  </div>
</template>
