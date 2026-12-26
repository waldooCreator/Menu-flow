<script setup>
/**
 * Conectar el computador que imprime (SPEC-028 §A6): tres pasos y un
 * número grande. No hay botón de «ya lo hice»: la pantalla pregunta cada
 * tres segundos y se da cuenta sola cuando el computador quedó conectado.
 *
 * El número vence a los 10 minutos; al vencer se ofrece otro, no un error.
 */
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { descargarPrograma, listarPuentes, pedirCodigoPuente } from "../../../api/impresion";
import { errorDe } from "../../../lib/impresoras";

const props = defineProps({
  // Los que ya estaban, para reconocer al que llega.
  conocidos: { type: Array, default: () => [] },
  // Al cambiar de computador, las impresoras ya están: no hay que agregarlas.
  hayImpresoras: { type: Boolean, default: false },
});
const emit = defineEmits(["conectado", "seguir", "cerrar"]);

const DIEZ_MINUTOS = 10 * 60 * 1000;

const codigo = ref("");
const vence = ref(0);
const ahora = ref(Date.now());
const pidiendo = ref(true);
const error = ref("");
const nuevo = ref(null); // el computador que acaba de llegar
const antes = new Map(props.conocidos.map((p) => [p.id, p.conectado]));

const segundos = computed(() => Math.max(0, Math.ceil((vence.value - ahora.value) / 1000)));
const vencido = computed(() => !!codigo.value && segundos.value === 0);
const reloj = computed(() => `${Math.floor(segundos.value / 60)}:${String(segundos.value % 60).padStart(2, "0")}`);
/** «482 913»: en dos grupos se dicta y se copia sin equivocarse. */
const codigoPartido = computed(() => codigo.value.replace(/^(\d{3})(\d{3})$/, "$1 $2"));

const bajando = ref(false);
const errorBajada = ref("");

async function bajarPrograma() {
  if (bajando.value) return;
  bajando.value = true;
  errorBajada.value = "";
  try {
    await descargarPrograma();
  } catch {
    // El error viene dentro de un archivo (responseType blob), no se puede leer.
    errorBajada.value = "No se pudo descargar. Intente de nuevo.";
  } finally {
    bajando.value = false;
  }
}

async function pedir() {
  pidiendo.value = true;
  error.value = "";
  try {
    const r = await pedirCodigoPuente();
    codigo.value = String(r.codigo);
    ahora.value = Date.now();
    // Con el reloj del celular mal puesto, la hora del servidor no sirve
    // para contar: se cuentan los diez minutos desde ahora.
    const falta = new Date(r.vence_en).getTime() - ahora.value;
    vence.value = ahora.value + (falta > 0 && falta <= DIEZ_MINUTOS ? falta : DIEZ_MINUTOS);
  } catch (e) {
    error.value = errorDe(e, "No se pudo crear el número. Intente de nuevo.");
  } finally {
    pidiendo.value = false;
  }
}

let mirando = false;
async function mirar() {
  if (mirando || nuevo.value || !codigo.value) return;
  mirando = true;
  try {
    const puentes = await listarPuentes();
    // Uno que no estaba, o uno que estaba sin conexión y volvió.
    const llego = puentes.find((p) => !antes.has(p.id) || (p.conectado && antes.get(p.id) === false));
    if (llego) {
      nuevo.value = llego;
      emit("conectado", puentes);
    }
  } catch {
    // Un sondeo perdido no es noticia: el siguiente viene en tres segundos.
  } finally {
    mirando = false;
  }
}

let segundero = null;
let sondeo = null;
onMounted(() => {
  pedir();
  segundero = setInterval(() => (ahora.value = Date.now()), 1000);
  sondeo = setInterval(mirar, 3000);
});
onBeforeUnmount(() => {
  clearInterval(segundero);
  clearInterval(sondeo);
});
</script>

<template>
  <!-- Quedó conectado: lo dice y ofrece lo que sigue -->
  <div v-if="nuevo" role="status" class="flex flex-col items-center rounded-grupo bg-white px-5 py-8 text-center shadow-grupo">
    <span class="grid size-16 place-items-center rounded-full bg-ajustes-suave text-panel-marca" aria-hidden="true">
      <svg class="size-8" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7" /></svg>
    </span>
    <p class="mt-4 text-[20px] font-extrabold tracking-[-0.01em]">«{{ nuevo.nombre }}» quedó conectado</p>
    <p class="mt-1.5 max-w-[24rem] text-[15px] leading-normal text-ajustes-texto-2">
      Déjelo encendido mientras el restaurante esté abierto.
      {{ hayImpresoras ? "Ahora imprima una prueba en cada impresora." : "Ahora escoja la impresora." }}
    </p>
    <button v-if="hayImpresoras" type="button" class="aj-boton mt-5 min-h-12 w-full max-w-xs" @click="emit('cerrar')">Ver mis impresoras</button>
    <template v-else>
      <button type="button" class="aj-boton mt-5 min-h-12 w-full max-w-xs" @click="emit('seguir')">Agregar impresora</button>
      <button type="button" class="aj-boton-claro mt-1" @click="emit('cerrar')">Más tarde</button>
    </template>
  </div>

  <div v-else class="flex flex-col gap-4">
    <ol class="divide-y divide-ajustes-separador overflow-hidden rounded-grupo bg-white shadow-grupo">
      <li class="flex gap-3.5 px-4 py-3.5 sm:px-5">
        <span class="paso" aria-hidden="true">1</span>
        <p class="min-w-0 flex-1 text-[15px] leading-snug">
          <strong class="block">Vaya al computador del restaurante</strong>
          <span class="text-ajustes-texto-2">El que está cerca de las impresoras y se queda encendido.</span>
        </p>
      </li>
      <li class="flex gap-3.5 px-4 py-3.5 sm:px-5">
        <span class="paso" aria-hidden="true">2</span>
        <div class="min-w-0 flex-1 text-[15px] leading-snug">
          <strong class="block">Abra el programa de impresión de MenúFlow</strong>
          <p class="text-ajustes-texto-2">Si todavía no lo tiene, entre a esta misma pantalla desde ese computador y descárguelo. Adentro vienen las instrucciones.</p>
          <button type="button" class="aj-boton-suave mt-2.5" :disabled="bajando" @click="bajarPrograma">{{ bajando ? "Descargando…" : "Descargar el programa" }}</button>
          <p v-if="errorBajada" role="alert" class="mt-2 text-[14px] font-semibold text-alerta">{{ errorBajada }}</p>
        </div>
      </li>
      <li class="flex gap-3.5 px-4 py-3.5 sm:px-5">
        <span class="paso" aria-hidden="true">3</span>
        <div class="min-w-0 flex-1">
          <p class="text-[15px] leading-snug font-bold">Escriba allá este número</p>

          <p v-if="pidiendo" class="mt-3 h-[4.5rem] animate-pulse rounded-[14px] bg-ajustes-chip" aria-label="Creando el número" />
          <template v-else-if="error">
            <p role="alert" class="mt-2 text-[14px] font-semibold text-alerta">{{ error }}</p>
            <button type="button" class="aj-boton-suave mt-3" @click="pedir">Intentar de nuevo</button>
          </template>
          <template v-else-if="vencido">
            <p class="mt-2 text-[14px] text-ajustes-texto-2">Ese número ya venció. No pasa nada: pida otro.</p>
            <button type="button" class="aj-boton mt-3" @click="pedir">Pedir otro número</button>
          </template>
          <template v-else>
            <p
              :aria-label="`Número: ${codigo.split('').join(' ')}`"
              class="mt-2.5 rounded-[14px] bg-ajustes-suave px-2 py-3.5 text-center text-[clamp(2.25rem,12vw,3.25rem)] leading-none font-extrabold tracking-[0.04em] whitespace-nowrap text-panel-marca tabular-nums"
            >{{ codigoPartido }}</p>
            <p class="mt-2 text-[13px] text-ajustes-texto-3">Sirve durante <strong class="tabular-nums">{{ reloj }}</strong> minutos.</p>
          </template>
        </div>
      </li>
    </ol>

    <p v-if="codigo && !vencido && !error" class="flex items-center gap-2.5 px-1 text-[14px] font-semibold text-ajustes-texto-2">
      <span class="size-2.5 shrink-0 animate-pulse rounded-full bg-ajustes-pendiente" aria-hidden="true" />
      Esperando al computador. Apenas se conecte, aquí le avisamos.
    </p>
  </div>
</template>

<style scoped>
.paso {
  display: grid;
  place-items: center;
  flex: none;
  width: 1.75rem;
  height: 1.75rem;
  border-radius: 999px;
  background: var(--color-panel-marca);
  color: #fff;
  font-size: 0.875rem;
  font-weight: 800;
}
</style>
