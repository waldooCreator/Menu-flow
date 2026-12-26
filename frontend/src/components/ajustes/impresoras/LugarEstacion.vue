<script setup>
/**
 * Una estación y por dónde le llegan los pedidos (SPEC-028, decisión 3):
 * pantalla y papel, solo papel o solo pantalla, y en cuál impresora.
 *
 * Una línea por lugar, con listas y no con tres botones: el mismo selector
 * repetido para cocina, bar, postres… llenaba la pantalla de un teléfono, y
 * lo que se quiere es ver de un vistazo cómo quedó cada uno. Con una sola
 * impresora no se pregunta cuál.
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
// Con varias impresoras la segunda lista tiene su puesto aunque ese lugar no la
// use: así las primeras quedan una debajo de la otra.
const dosListas = computed(() => props.impresoras.length > 1 || !!enEspera.value);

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
  <div class="@container px-4 py-3 sm:px-5">
    <div class="grid items-center gap-x-6 gap-y-2" :class="dosListas ? '@xl:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]' : 'grid-cols-[minmax(0,1fr)_minmax(0,11.5rem)]'">
      <h4 class="min-w-0 text-[16px] leading-snug font-extrabold break-words">{{ estacion.nombre }}</h4>
      <div class="grid min-w-0 gap-2" :class="{ 'grid-cols-2': dosListas }">
        <select
          :value="modo" :aria-label="`Por dónde le llegan los pedidos a ${estacion.nombre}`"
          class="aj-campo min-w-0 px-2.5 text-[15px]! font-semibold" @change="cambiarModo($event.target.value)"
        >
          <option v-for="m in MODOS" :key="m.v" :value="m.v">{{ m.n }}</option>
        </select>
        <select
          v-if="dosListas && modo !== 'pantalla'"
          :value="estacion.impresora ?? ''" :aria-label="`Impresora de ${estacion.nombre}`"
          :aria-describedby="enEspera ? `${base}-falta` : undefined"
          class="aj-campo min-w-0 px-2.5 text-[15px]! font-semibold" :class="{ 'border-ajustes-pendiente!': enEspera }"
          @change="cambiarImpresora"
        >
          <option value="" disabled>¿Cuál impresora?</option>
          <option v-for="i in impresoras" :key="i.id" :value="i.id">{{ i.nombre }}{{ i.activa ? "" : " (apagada)" }}</option>
        </select>
      </div>
    </div>
    <p v-if="enEspera" :id="`${base}-falta`" role="status" class="mt-2 text-[13px] font-semibold text-[#7A5000]">Escoja la impresora para guardar este cambio.</p>
    <p v-else-if="elegida && !elegida.activa" class="mt-2 text-[13px] font-semibold text-alerta">
      «{{ elegida.nombre }}» está apagada: por ahora los pedidos salen en la pantalla.
    </p>
  </div>
</template>
