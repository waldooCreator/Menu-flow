<script setup>
/**
 * Agregar una impresora en tres pasos cortos (SPEC-028 §A1): escogerla de
 * las que encontró el computador, ponerle nombre y papel, e imprimir una
 * prueba. Con `impresora` sirve también para cambiarle los datos, y
 * entonces empieza en el segundo paso.
 *
 * - Escribir la dirección a mano es la salida, no la entrada: casi siempre
 *   la impresora ya está en la lista.
 * - Lo técnico (puerto, lenguaje, copias) queda en «Más opciones» con
 *   valores que sirven para casi todas.
 * - Se guarda ANTES de la prueba. Si algo sale mal no se pierde lo escrito,
 *   y volver a los datos corrige la misma impresora, no crea otra.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import {
  guardarImpresora, listarImpresoras, listarPuentes, probarImpresora,
} from "../../../api/impresion";
import { TAMANOS, errorDe, motivoSencillo } from "../../../lib/impresoras";

const props = defineProps({
  impresora: { type: Object, default: null }, // la que se edita, o null
  puentes: { type: Array, default: () => [] },
  impresoras: { type: Array, default: () => [] },
  lugares: { type: Array, default: () => [] }, // nombres sugeridos: Cocina, Bar, Caja…
});
const emit = defineEmits(["cambio", "listo"]);

const PUERTO = 9100; // el de casi todas las impresoras de tiquetes en red

const paso = ref(props.impresora ? "datos" : "escoger"); // escoger | mano | datos | prueba
const titulo = ref(null);
const computadores = ref(props.puentes);
const guardada = ref(props.impresora); // lo que ya está en el servidor
const datos = reactive({
  nombre: props.impresora?.nombre ?? "",
  conexion: props.impresora?.conexion ?? "red",
  direccion: props.impresora?.direccion ?? "",
  puerto: props.impresora?.puerto || PUERTO,
  cola: props.impresora?.cola ?? "",
  ancho: props.impresora?.ancho ?? 80,
  lenguaje: props.impresora?.lenguaje ?? "escpos",
  copias: props.impresora?.copias || 1,
  puente: props.impresora?.puente ?? props.puentes.find((p) => p.conectado)?.id ?? props.puentes[0]?.id ?? null,
});
const error = ref("");
const ocupado = ref(false);

async function irA(nuevo) {
  paso.value = nuevo;
  error.value = "";
  await nextTick();
  titulo.value?.focus();
}

/* --- Paso 1: escoger ------------------------------------------------------ */

const mismaImpresora = (a, b) => a.conexion === b.conexion
  && (a.conexion === "red" ? a.direccion === b.direccion : a.cola === b.cola && a.puente === b.puente);

/** Todo lo que ven los computadores, marcando lo que ya se agregó. */
const encontradas = computed(() => computadores.value.flatMap((p) =>
  (p.impresoras_vistas ?? []).map((v) => {
    const conexion = v.conexion === "red" ? "red" : "sistema";
    const vista = {
      conexion, puente: p.id, computador: p.nombre,
      direccion: v.direccion ?? "", cola: v.cola ?? "", puerto: v.puerto,
      nombre: v.nombre || v.cola || v.direccion,
    };
    return { ...vista, clave: `${p.id}-${conexion}-${vista.direccion || vista.cola}`, agregada: props.impresoras.some((i) => mismaImpresora(i, vista)) };
  }),
).sort((a, b) => a.agregada - b.agregada));

const variosComputadores = computed(() => computadores.value.length > 1);
const conectado = computed(() => computadores.value.some((p) => p.conectado));

function escoger(v) {
  Object.assign(datos, {
    conexion: v.conexion, direccion: v.direccion, cola: v.cola,
    puerto: v.puerto || PUERTO, puente: v.puente,
  });
  irA("datos");
}

/* --- A mano --------------------------------------------------------------- */

/** «http://192.168.1.50:9100/» se entiende igual que «192.168.1.50». */
function limpiarDireccion() {
  const limpia = datos.direccion.trim().replace(/^\w+:\/\//, "").replace(/\/.*$/, "");
  const [, sola, puerto] = limpia.match(/^([^:]+):(\d{1,5})$/) ?? [];
  datos.direccion = sola ?? limpia;
  if (puerto) datos.puerto = Number(puerto);
}

/** Qué le falta a la conexión, en palabras; vacío si está completa. */
function faltaConexion() {
  if (datos.conexion === "red") {
    limpiarDireccion();
    if (!datos.direccion) return "Escriba la dirección de la impresora.";
    if (!/^[\w.-]+$/.test(datos.direccion)) return "Esa dirección no parece correcta. Es como 192.168.1.50.";
    return "";
  }
  datos.cola = datos.cola.trim();
  return datos.cola ? "" : "Escriba el nombre de la impresora, tal como sale en el computador.";
}

function seguirAMano() {
  error.value = faltaConexion();
  if (!error.value) irA("datos");
}

/* --- Paso 2: nombre y papel ----------------------------------------------- */

const sugeridos = computed(() => {
  const usados = new Set(props.impresoras.filter((i) => i.id !== guardada.value?.id).map((i) => i.nombre.toLowerCase()));
  return props.lugares.filter((n) => !usados.has(n.toLowerCase()));
});

// Una impresora de hoja no entiende el lenguaje de las de tiquete. Se
// cambia sola con el papel, salvo que la persona ya lo haya escogido.
const lenguajeAMano = ref(!!props.impresora);
function ponerAncho(ancho) {
  datos.ancho = ancho;
  if (!lenguajeAMano.value) datos.lenguaje = ancho === 0 ? "texto" : "escpos";
}

async function guardar() {
  if (ocupado.value) return;
  datos.nombre = datos.nombre.trim();
  error.value = !datos.nombre ? "Póngale un nombre, por ejemplo «Cocina»." : faltaConexion();
  if (error.value) return;
  const red = datos.conexion === "red";
  ocupado.value = true;
  try {
    guardada.value = await guardarImpresora(guardada.value?.id ?? null, {
      nombre: datos.nombre,
      conexion: datos.conexion,
      direccion: red ? datos.direccion : "",
      puerto: Number(datos.puerto) || PUERTO,
      cola: red ? "" : datos.cola,
      ancho: datos.ancho,
      lenguaje: datos.lenguaje,
      copias: Math.min(5, Math.max(1, Number(datos.copias) || 1)),
      puente: datos.puente,
      ...(guardada.value ? {} : { activa: true }),
    });
    emit("cambio");
    await irA("prueba");
    probar();
  } catch (e) {
    error.value = errorDe(e, "No se pudo guardar. Intente de nuevo.");
  } finally {
    ocupado.value = false;
  }
}

/* --- Paso 3: la prueba ----------------------------------------------------- */

const prueba = ref("enviando"); // enviando | enviada | mal
const motivo = ref("");
const intentos = ref(0);
let vigilante = null;

const computador = computed(() => computadores.value.find((p) => p.id === guardada.value?.puente) ?? null);
const computadorApagado = computed(() => !!computador.value && !computador.value.conectado);

async function probar() {
  clearInterval(vigilante);
  prueba.value = "enviando";
  motivo.value = "";
  error.value = "";
  intentos.value += 1;
  try {
    await probarImpresora(guardada.value.id);
    prueba.value = "enviada";
    vigilar();
  } catch (e) {
    prueba.value = "mal";
    motivo.value = errorDe(e, "No se pudo mandar la prueba.");
  }
}

/**
 * La persona responde «¿Salió bien?», pero si la impresora se queja se dice
 * de una vez. La primera mirada se da a los cinco segundos: antes, el error
 * que se ve podría ser el del intento anterior.
 */
function vigilar() {
  let miradas = 0;
  vigilante = setInterval(async () => {
    if (++miradas > 6 || prueba.value !== "enviada") return clearInterval(vigilante);
    try {
      const [lista, puentes] = await Promise.all([listarImpresoras(), listarPuentes()]);
      computadores.value = puentes;
      const yo = lista.find((i) => i.id === guardada.value.id);
      if (yo && ["error", "sin_conexion"].includes(yo.estado) && !computadorApagado.value) {
        motivo.value = motivoSencillo(yo.ultimo_error);
      } else {
        motivo.value = "";
      }
    } catch {
      // Se vuelve a mirar en un momento.
    }
  }, 5000);
}

function noSalio() {
  clearInterval(vigilante);
  prueba.value = "mal";
}

const consejos = computed(() => [
  "Mire que esté encendida, con papel y con la tapa bien cerrada.",
  guardada.value?.conexion === "red"
    ? "Mire que esté conectada al mismo internet que el computador."
    : "Mire que el cable esté bien puesto, o que el Bluetooth esté encendido.",
  "Si salieron símbolos raros, toque «Cambiar los datos», abra «Más opciones» y escoja «Solo texto».",
  "Si salió cortada o muy angosta, cambie el tamaño del papel.",
]);

function terminar() {
  emit("cambio");
  emit("listo", guardada.value);
}

/* --- Mientras se escoge, la lista se refresca sola ------------------------- */

let sondeo = null;
onMounted(() => {
  sondeo = setInterval(async () => {
    if (paso.value !== "escoger") return;
    try {
      computadores.value = await listarPuentes();
    } catch {
      // Se queda con la lista que ya tenía.
    }
  }, 5000);
});
onBeforeUnmount(() => {
  clearInterval(sondeo);
  clearInterval(vigilante);
});
</script>

<template>
  <!-- ===== Escoger de la lista ===== -->
  <div v-if="paso === 'escoger'">
    <h3 ref="titulo" tabindex="-1" class="titulo">¿Cuál impresora?</h3>
    <p class="ayuda">
      {{ encontradas.length ? "Estas son las que encontró el computador. Toque la suya." : "Todavía no aparece ninguna." }}
    </p>

    <ul v-if="encontradas.length" class="mt-4 divide-y divide-ajustes-separador overflow-hidden rounded-grupo bg-white shadow-grupo">
      <li v-for="v in encontradas" :key="v.clave">
        <button
          type="button" :disabled="v.agregada" @click="escoger(v)"
          class="aj-pulsa flex min-h-16 w-full items-center gap-3 px-4 py-3 text-left hover:bg-ajustes-campo disabled:cursor-default disabled:opacity-60 sm:px-5"
        >
          <span class="min-w-0 flex-1">
            <span class="block text-[16px] font-bold break-words">{{ v.nombre }}</span>
            <span class="block text-[13px] text-ajustes-texto-3">
              {{ v.conexion === "red" ? "Conectada a la red" : "Conectada al computador" }}<template v-if="variosComputadores"> · {{ v.computador }}</template>
            </span>
          </span>
          <span v-if="v.agregada" class="shrink-0 text-[13px] font-bold text-ajustes-texto-3">Ya está</span>
          <svg v-else class="size-4 shrink-0 text-ajustes-texto-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
        </button>
      </li>
    </ul>
    <div v-else class="mt-4 rounded-grupo bg-white p-5 text-[15px] leading-normal text-ajustes-texto-2 shadow-grupo">
      <p v-if="conectado">Enciéndala y conéctela al computador o a la red. Esta lista se actualiza sola.</p>
      <p v-else>El computador está sin conexión. Enciéndalo y revise que tenga internet; la lista se llena sola.</p>
    </div>

    <button type="button" class="aj-boton-claro mt-3 w-full text-panel-marca" @click="irA('mano')">No aparece: escribirla a mano</button>
  </div>

  <!-- ===== A mano ===== -->
  <form v-else-if="paso === 'mano'" class="flex flex-col gap-4" @submit.prevent="seguirAMano">
    <div>
      <h3 ref="titulo" tabindex="-1" class="titulo">¿Cómo está conectada?</h3>
      <div class="mt-3 flex flex-col gap-2.5" role="radiogroup" aria-label="Cómo está conectada">
        <label
          v-for="o in [
            { v: 'red', n: 'Con cable de red o wifi', d: 'La impresora tiene su propia dirección.' },
            { v: 'sistema', n: 'A un computador', d: 'Por cable USB o Bluetooth, y ya está instalada allá.' },
          ]" :key="o.v"
          class="opcion" :class="{ 'opcion--si': datos.conexion === o.v }"
        >
          <input v-model="datos.conexion" type="radio" name="conexion" :value="o.v" class="size-5 shrink-0 accent-panel-marca" @change="error = ''" />
          <span class="min-w-0"><strong class="block text-[16px]">{{ o.n }}</strong><span class="text-[14px] text-ajustes-texto-2">{{ o.d }}</span></span>
        </label>
      </div>
    </div>

    <div v-if="datos.conexion === 'red'">
      <label for="imp-direccion" class="campo-nombre">Dirección de la impresora</label>
      <input
        id="imp-direccion" v-model="datos.direccion" type="text" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false"
        placeholder="192.168.1.50" aria-describedby="imp-direccion-ayuda" :aria-invalid="error ? 'true' : undefined"
        class="aj-campo bg-white" @input="error = ''"
      />
      <p id="imp-direccion-ayuda" class="campo-ayuda">
        Para saberla: apague la impresora y enciéndala con el botón de avanzar papel oprimido. Casi todas imprimen un papel donde dice «IP».
      </p>
    </div>
    <div v-else>
      <label for="imp-cola" class="campo-nombre">Nombre de la impresora en el computador</label>
      <input
        id="imp-cola" v-model="datos.cola" type="text" autocomplete="off" autocapitalize="off" spellcheck="false"
        placeholder="POS-80" aria-describedby="imp-cola-ayuda" :aria-invalid="error ? 'true' : undefined"
        class="aj-campo bg-white" @input="error = ''"
      />
      <p id="imp-cola-ayuda" class="campo-ayuda">Igual a como sale en la lista de impresoras de ese computador, con mayúsculas y espacios.</p>
    </div>

    <div v-if="variosComputadores">
      <label for="imp-puente" class="campo-nombre">¿Qué computador la usa?</label>
      <select id="imp-puente" v-model="datos.puente" class="aj-campo bg-white">
        <option v-for="p in computadores" :key="p.id" :value="p.id">{{ p.nombre }}</option>
      </select>
    </div>

    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <div class="flex flex-col-reverse gap-2 sm:flex-row">
      <button type="button" class="aj-boton-suave min-h-12 flex-1" @click="irA('escoger')">Volver a la lista</button>
      <button type="submit" class="aj-boton min-h-12 flex-1">Continuar</button>
    </div>
  </form>

  <!-- ===== Nombre y papel ===== -->
  <form v-else-if="paso === 'datos'" class="flex flex-col gap-5" @submit.prevent="guardar">
    <h3 ref="titulo" tabindex="-1" class="titulo">Nombre y papel</h3>

    <div>
      <label for="imp-nombre" class="campo-nombre">¿Cómo la quiere llamar?</label>
      <input
        id="imp-nombre" v-model="datos.nombre" type="text" maxlength="60" autocomplete="off" placeholder="Cocina"
        :aria-invalid="error && !datos.nombre ? 'true' : undefined" class="aj-campo bg-white" @input="error = ''"
      />
      <div v-if="sugeridos.length" class="mt-2.5 flex flex-wrap gap-2" aria-label="Nombres sugeridos">
        <button v-for="n in sugeridos" :key="n" type="button" class="aj-chip max-w-full" @click="datos.nombre = n; error = ''"><span class="truncate">{{ n }}</span></button>
      </div>
    </div>

    <fieldset class="min-w-0">
      <legend class="campo-nombre">¿Qué papel usa?</legend>
      <div class="grid gap-2.5 sm:grid-cols-3">
        <label v-for="t in TAMANOS" :key="t.valor" class="opcion" :class="{ 'opcion--si': datos.ancho === t.valor }">
          <input type="radio" name="ancho" :value="t.valor" :checked="datos.ancho === t.valor" class="size-5 shrink-0 accent-panel-marca" @change="ponerAncho(t.valor)" />
          <span class="min-w-0"><strong class="block text-[15px] leading-tight">{{ t.nombre }}</strong><span class="text-[13px] leading-tight text-ajustes-texto-2">{{ t.detalle }}</span></span>
        </label>
      </div>
    </fieldset>

    <!-- Al cambiar los datos, la dirección va a la vista: es lo que más cambia. -->
    <template v-if="props.impresora">
      <div v-if="datos.conexion === 'red'">
        <label for="imp-direccion-2" class="campo-nombre">Dirección de la impresora</label>
        <input id="imp-direccion-2" v-model="datos.direccion" type="text" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false" class="aj-campo bg-white" @input="error = ''" />
      </div>
      <div v-else>
        <label for="imp-cola-2" class="campo-nombre">Nombre de la impresora en el computador</label>
        <input id="imp-cola-2" v-model="datos.cola" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" class="aj-campo bg-white" @input="error = ''" />
      </div>
      <div v-if="variosComputadores || (computadores.length && !computador)">
        <label for="imp-puente-2" class="campo-nombre">¿Qué computador la usa?</label>
        <select id="imp-puente-2" v-model="datos.puente" class="aj-campo bg-white">
          <option v-for="p in computadores" :key="p.id" :value="p.id">{{ p.nombre }}</option>
        </select>
      </div>
    </template>

    <details class="mas rounded-grupo bg-white shadow-grupo">
      <summary class="flex min-h-13 cursor-pointer items-center gap-2 px-4 text-[15px] font-bold sm:px-5">
        <span class="flex-1">Más opciones</span>
        <svg class="flecha size-4 text-ajustes-texto-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </summary>
      <div class="flex flex-col gap-4 border-t border-ajustes-separador px-4 py-4 sm:px-5">
        <p class="text-[13px] leading-snug text-ajustes-texto-3">Así como está sirve para casi todas. Cámbielo solo si la prueba sale mal.</p>
        <div>
          <label for="imp-lenguaje" class="campo-nombre">Cómo se le habla a la impresora</label>
          <select id="imp-lenguaje" v-model="datos.lenguaje" class="aj-campo" @change="lenguajeAMano = true">
            <option value="escpos">De tiquetes (ESC/POS)</option>
            <option value="texto">Solo texto</option>
          </select>
        </div>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label for="imp-copias" class="campo-nombre">Copias de cada papel</label>
            <input id="imp-copias" v-model="datos.copias" type="number" min="1" max="5" inputmode="numeric" class="aj-campo tabular-nums" />
          </div>
          <div v-if="datos.conexion === 'red'">
            <label for="imp-puerto" class="campo-nombre">Puerto</label>
            <input id="imp-puerto" v-model="datos.puerto" type="number" min="1" max="65535" inputmode="numeric" class="aj-campo tabular-nums" />
          </div>
        </div>
      </div>
    </details>

    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <div class="flex flex-col-reverse gap-2 sm:flex-row">
      <button v-if="!guardada" type="button" class="aj-boton-suave min-h-12 flex-1" @click="irA('escoger')">Atrás</button>
      <button type="submit" class="aj-boton min-h-12 flex-1" :disabled="ocupado">{{ ocupado ? "Guardando…" : "Guardar y probar" }}</button>
    </div>
  </form>

  <!-- ===== La prueba ===== -->
  <div v-else>
    <template v-if="prueba !== 'mal'">
      <h3 ref="titulo" tabindex="-1" class="titulo">{{ prueba === "enviando" ? "Mandando la prueba…" : "¿Salió bien?" }}</h3>
      <p class="ayuda" role="status">
        <template v-if="computadorApagado">El computador «{{ computador.nombre }}» está sin conexión. La prueba sale apenas vuelva.</template>
        <template v-else-if="motivo">{{ motivo }}</template>
        <template v-else>Mire la impresora «{{ guardada?.nombre }}»: debe salir un papel de prueba en unos segundos.</template>
      </p>
      <div class="mt-5 flex flex-col gap-2 sm:flex-row-reverse">
        <button type="button" class="aj-boton min-h-12 flex-1" :disabled="prueba === 'enviando'" @click="terminar">Sí, salió bien</button>
        <button type="button" class="aj-boton-suave min-h-12 flex-1" :disabled="prueba === 'enviando'" @click="noSalio">No salió bien</button>
      </div>
      <button v-if="prueba === 'enviada'" type="button" class="aj-boton-claro mt-2 w-full" @click="probar">Imprimir otra prueba</button>
    </template>

    <template v-else>
      <h3 ref="titulo" tabindex="-1" class="titulo">Revisemos juntos</h3>
      <p v-if="motivo" class="error mt-3" role="alert">{{ motivo }}</p>
      <ul class="mt-4 divide-y divide-ajustes-separador overflow-hidden rounded-grupo bg-white shadow-grupo">
        <li v-for="c in consejos" :key="c" class="px-4 py-3 text-[15px] leading-snug sm:px-5">{{ c }}</li>
      </ul>
      <div class="mt-4 flex flex-col gap-2 sm:flex-row-reverse">
        <button type="button" class="aj-boton min-h-12 flex-1" @click="probar">Probar otra vez</button>
        <button type="button" class="aj-boton-suave min-h-12 flex-1" @click="irA('datos')">Cambiar los datos</button>
      </div>
      <button type="button" class="aj-boton-claro mt-2 w-full whitespace-normal!" @click="terminar">
        {{ intentos > 1 ? "Dejarla guardada y revisarla después" : "Seguir después" }}
      </button>
    </template>
  </div>
</template>

<style scoped>
.titulo {
  font-size: 1.1875rem;
  line-height: 1.25;
  font-weight: 800;
  letter-spacing: -0.01em;
  outline: none !important;
}
.ayuda {
  margin-top: 0.25rem;
  font-size: 0.9375rem;
  line-height: 1.45;
  color: var(--color-ajustes-texto-2);
}
.campo-nombre {
  display: block;
  margin-bottom: 0.375rem;
  font-size: 0.9375rem;
  font-weight: 700;
}
.campo-ayuda {
  margin-top: 0.375rem;
  font-size: 0.8125rem;
  line-height: 1.4;
  color: var(--color-ajustes-texto-3);
}
.error {
  border-radius: 12px;
  background: rgb(176 0 32 / 0.08);
  padding: 0.625rem 0.875rem;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--color-alerta);
}
.opcion {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  min-height: 3.5rem;
  padding: 0.625rem 0.875rem;
  border-radius: 14px;
  background: #fff;
  box-shadow: 0 0 0 1px rgb(0 0 0 / 0.08);
  cursor: pointer;
}
.opcion--si {
  background: var(--color-ajustes-suave);
  box-shadow: 0 0 0 2px var(--color-panel-marca);
}
.opcion:focus-within {
  outline: 3px solid rgb(0 71 60 / 0.45);
  outline-offset: 2px;
}
summary {
  list-style: none;
}
summary::-webkit-details-marker {
  display: none;
}
.flecha {
  transition: transform 220ms var(--ease-resorte);
}
.mas[open] .flecha {
  transform: rotate(180deg);
}
</style>
