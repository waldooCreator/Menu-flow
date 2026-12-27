<script setup>
/**
 * Tablero de una estación (SPEC-005), pensado como pantalla de cocina:
 * tarjetas grandes, ítems visibles de un vistazo, un solo botón grande por
 * tarjeta. El color aquí significa URGENCIA (el cronómetro), no marca.
 *
 * Se lee de pie y a más de un metro, con la tablet pegada a la pared: los
 * platos van en letra grande y la columna vacía se encoge para darle el ancho
 * a la que tiene trabajo. Antes, con todo «Por preparar», dos tercios de la
 * pantalla decían «Sin comandas» y lo que había que leer iba apretado.
 *
 * Nota de alcance: no hay estación asignada por usuario todavía (falta
 * roles finos, SPEC-007) — quien entra elige la estación de la lista.
 */
import { ref, computed, onMounted, onUnmounted, reactive, watch } from "vue";
import {
  listarEstaciones, listarComandas, marcarEnPreparacion, marcarLista, marcarNovedadesVistas,
} from "../../api/estaciones";
import { cambiarDisponibilidad, listarPlatos } from "../../api/menu";
import { conexion } from "../../api/cliente";
import { obtenerConfiguracionPublica } from "../../api/configuracion";
import { usarTimbreCocina } from "../../lib/timbreCocina";
import BotonImprimir from "../../components/BotonImprimir.vue";
import HojaInterna from "../../components/HojaInterna.vue";
import MarcoInterno from "../../components/MarcoInterno.vue";
import Esqueleto from "../../components/Esqueleto.vue";
import ErrorCarga from "../../components/ErrorCarga.vue";

const estaciones = ref([]);
const estacionId = ref(null);
// La tablet del bar es siempre la del bar: se recuerda en este aparato.
const CLAVE_ESTACION = "menuflow_estacion";
watch(estacionId, (id) => {
  if (id) localStorage.setItem(CLAVE_ESTACION, String(id));
});
const cargando = ref(true);
// Con la red caída el tablero parece tranquilo y no lo está: hay que decirlo.
const sinConexion = ref(false);
const enCurso = reactive(new Set()); // comandas con un toque en camino
// Configuración → Operación → "Unificar estaciones" (SPEC-023, sección 7).
// Encendido: un solo tablero con las comandas de todas las estaciones.
const unificadas = ref(false);
const comandas = ref([]);
const timbre = usarTimbreCocina();
const { encendido: conSonido, faltaToque } = timbre;
const platos = ref([]);
const busquedaPlato = ref("");
const avisoDisponibilidad = ref(null);
const avisoTablero = ref(null);
const disponibilidadAbierta = ref(false);
const umbralAmarillo = ref(10);
const umbralRojo = ref(20);
const ahora = ref(Date.now());
let temporizador = null;
let reloj = null;
let temporizadorDisponibilidad = null;

const COLUMNAS = [
  { clave: "pendiente", titulo: "Por preparar", punto: "bg-panel-tinta" },
  { clave: "en_preparacion", titulo: "En preparación", punto: "bg-amber-500" },
  { clave: "lista", titulo: "Listas", punto: "bg-emerald-600" },
];

const porColumna = computed(() => {
  const mapa = {};
  for (const col of COLUMNAS) {
    // Las comandas de pedidos ya entregados salen del tablero: son historia.
    mapa[col.clave] = comandas.value.filter(
      (c) => c.estado === col.clave && c.pedido_estado !== "entregado"
    );
  }
  return mapa;
});

function minutosDesde(iso) {
  return Math.max(0, Math.floor((ahora.value - new Date(iso).getTime()) / 60000));
}

/** Cronómetro que envejece (SPEC-005): verde <10, ámbar 10-20, rojo >20. */
function colorTiempo(minutos) {
  if (minutos >= umbralRojo.value) return "bg-red-700 text-white";
  if (minutos >= umbralAmarillo.value) return "bg-amber-300 text-amber-950";
  return "bg-emerald-100 text-emerald-900";
}

/** «95 min» obliga a dividir; «1 h 35» no. */
function tiempoLegible(minutos) {
  return minutos < 60 ? `${minutos} min` : `${Math.floor(minutos / 60)} h ${minutos % 60}`;
}

/**
 * El ancho va a donde hay trabajo; la columna vacía queda en su título.
 *
 * - En tablet van dos columnas: a la izquierda lo que falta por preparar, a la
 *   derecha lo que está en marcha y lo listo, uno debajo del otro. Tres
 *   columnas de 250 px partían cada plato en tres renglones.
 * - En pantalla ancha, tres; y si se acumula trabajo por preparar, esa crece.
 */
const VACIA = "minmax(10.5rem, 0.28fr)";
const anchoColumnas = computed(() => {
  const [pendientes, enMarcha, listas] = COLUMNAS.map((c) => porColumna.value[c.clave].length);
  if (!pendientes && !enMarcha && !listas) {
    return { "--dos": "repeat(2, minmax(0, 1fr))", "--tres": "repeat(3, minmax(0, 1fr))" };
  }
  const tres = (n) => (n >= 4 ? "minmax(0, 1.8fr)" : n ? "minmax(0, 1fr)" : VACIA);
  return {
    "--dos": `${pendientes ? "minmax(0, 1.2fr)" : VACIA} ${enMarcha || listas ? "minmax(0, 1fr)" : VACIA}`,
    "--tres": [pendientes, enMarcha, listas].map(tres).join(" "),
  };
});

const agotados = computed(() => platos.value.filter((p) => !p.disponible).length);

const tieneNovedades = (comanda) => (comanda.novedades?.length ?? 0) > 0;

const platosFiltrados = computed(() => {
  const termino = busquedaPlato.value.trim().toLowerCase();
  if (!termino) return platos.value;
  return platos.value.filter((plato) => plato.nombre.toLowerCase().includes(termino));
});

let quitarAvisoDisponibilidad = null;
function avisarDisponibilidad(texto, error = false) {
  avisoDisponibilidad.value = { texto, error };
  clearTimeout(quitarAvisoDisponibilidad);
  quitarAvisoDisponibilidad = setTimeout(() => (avisoDisponibilidad.value = null), 4000);
}

async function cargarPlatos() {
  try {
    const actualizados = await listarPlatos();
    const porId = new Map(actualizados.map((plato) => [plato.id, plato]));
    for (const plato of platos.value) {
      const actualizado = porId.get(plato.id);
      if (actualizado) Object.assign(plato, actualizado);
    }
    if (!platos.value.length) platos.value = actualizados;
  } catch {
    // El tablero de comandas sigue funcionando aunque falle este refresco.
  }
}

const cambiando = reactive(new Set()); // platos con un toque en camino
async function alternarDisponibilidad(plato) {
  if (cambiando.has(plato.id)) return;
  cambiando.add(plato.id);
  const siguiente = !plato.disponible;
  try {
    const actualizado = await cambiarDisponibilidad(plato.id, siguiente);
    Object.assign(plato, actualizado);
    avisarDisponibilidad(
      siguiente ? `«${plato.nombre}» quedó disponible.` : `«${plato.nombre}» quedó agotado.`,
    );
  } catch (error) {
    avisarDisponibilidad(
      error.response?.data?.detalle || "No se pudo cambiar la disponibilidad. Revise la conexión e intente de nuevo.", true,
    );
  } finally {
    cambiando.delete(plato.id);
  }
}

async function confirmarVisto(comanda) {
  // Optimista: el rojo se apaga de inmediato. Si la llamada falla, el
  // siguiente sondeo lo devuelve solo.
  comanda.novedades = [];
  version += 1;
  try {
    await marcarNovedadesVistas(comanda.id);
  } catch {
    avisarTablero("No se pudo marcar como visto. Revise la conexión.");
  }
}

/** Sin impresora en su estación, «Imprimir otra vez» sería un botón muerto. */
function tieneImpresora(comanda) {
  return estaciones.value.some((e) => e.id === comanda.estacion && e.impresora);
}

// Sube con cada toque: una consulta que salió antes trae la comanda como
// estaba y la devolvería a su columna por un instante.
let version = 0;
async function cargarComandas() {
  const v = version;
  const estacion = unificadas.value ? undefined : estacionId.value;
  if (estacion === null) return;
  try {
    const nuevas = await listarComandas(estacion);
    // Cambiaron de estación mientras esta respuesta venía: ya no es la que se mira.
    if (v !== version || (!unificadas.value && estacion !== estacionId.value)) return;
    comandas.value = nuevas;
    timbre.revisar(nuevas);
    sinConexion.value = false;
  } catch {
    sinConexion.value = true;
  }
}

function cambiarEstacion() {
  comandas.value = [];
  timbre.olvidar();
  cargarComandas();
}

/**
 * Si otra persona se adelantó (el servidor responde 409), se dice por qué y
 * se recarga: la tarjeta que se ve ya no es la real. Sin esto el botón
 * parecía no hacer nada hasta el siguiente sondeo.
 */
async function cambiarEstado(accion, comanda) {
  // Un doble toque mandaba la comanda dos pasos adelante o daba un error.
  if (enCurso.has(comanda.id)) return;
  enCurso.add(comanda.id);
  version += 1;
  try {
    await accion(comanda.id);
  } catch (error) {
    avisarTablero(error.response?.data?.detalle || "No se pudo actualizar la comanda. Revise la conexión e intente de nuevo.");
  }
  version += 1;
  await cargarComandas();
  enCurso.delete(comanda.id);
}

let quitarAvisoTablero = null;
function avisarTablero(texto) {
  avisoTablero.value = texto;
  clearTimeout(quitarAvisoTablero);
  quitarAvisoTablero = setTimeout(() => (avisoTablero.value = null), 6000);
}

const empezar = (comanda) => cambiarEstado(marcarEnPreparacion, comanda);
const marcarComoLista = (comanda) => cambiarEstado(marcarLista, comanda);

onMounted(async () => {
  try {
    const configuracion = await obtenerConfiguracionPublica();
    const amarillo = Number(configuracion["umbral-cronometro-amarillo"]);
    const rojo = Number(configuracion["umbral-cronometro-rojo"]);
    if (Number.isFinite(amarillo) && amarillo >= 0) umbralAmarillo.value = amarillo;
    if (Number.isFinite(rojo) && rojo >= umbralAmarillo.value) umbralRojo.value = rojo;
    unificadas.value = configuracion["estaciones-unificadas"] === true;
  } catch {
    // Los umbrales predeterminados mantienen operativo el tablero.
  }
  if (desmontado) return;
  // Los relojes arrancan ya: si la primera consulta falla (la tablet encendió
  // antes que el wifi), el tablero se recupera solo en vez de quedarse muerto.
  temporizador = setInterval(sondear, 5000);
  temporizadorDisponibilidad = setInterval(cargarPlatos, 60000);
  reloj = setInterval(() => { ahora.value = Date.now(); }, 30000);
  await Promise.all([sondear(), cargarPlatos()]);
  cargando.value = false;
});

let desmontado = false;
async function sondear() {
  if (!estaciones.value.length) {
    try {
      estaciones.value = await listarEstaciones();
    } catch {
      sinConexion.value = true;
      return;
    }
    const recordada = Number(localStorage.getItem(CLAVE_ESTACION));
    estacionId.value = (estaciones.value.find((e) => e.id === recordada) ?? estaciones.value[0])?.id ?? null;
  }
  await cargarComandas();
}

onUnmounted(() => {
  desmontado = true;
  clearInterval(temporizador);
  clearInterval(temporizadorDisponibilidad);
  clearInterval(reloj);
});
</script>

<template>
  <MarcoInterno titulo="Cocina" ancho="max-w-none">
    <template #acciones>
      <select
        v-if="!unificadas && estaciones.length > 1"
        v-model.number="estacionId" @change="cambiarEstacion"
        aria-label="Estación"
        class="hidden min-h-11 cursor-pointer rounded-xl bg-black/5 px-4 text-[16px] font-bold sm:block"
      >
        <option v-for="e in estaciones" :key="e.id" :value="e.id">{{ e.nombre }}</option>
      </select>
      <button
        @click="timbre.alternar" :aria-pressed="conSonido" aria-label="Sonido de pedidos nuevos"
        :title="conSonido ? 'Sonido encendido' : 'Sonido apagado'"
        class="aj-pulsa grid size-11 shrink-0 place-items-center rounded-xl"
        :class="conSonido ? 'bg-black/5' : 'bg-alerta/10 text-alerta'"
      >
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M11 5 6.500 9H3v6h3.500L11 19z" />
          <path v-if="conSonido" d="M15 9.500a4 4 0 0 1 0 5M18 7a8 8 0 0 1 0 10" />
          <path v-else d="m15.500 9.500 5 5M20.500 9.500l-5 5" />
        </svg>
      </button>
      <button @click="disponibilidadAbierta = true" class="aj-boton-suave px-3 text-[16px] sm:px-4">
        Agotados<span v-if="agotados" class="grid h-6 min-w-6 place-items-center rounded-full bg-alerta px-1.5 text-[14px] font-bold text-white tabular-nums">{{ agotados }}</span>
      </button>
    </template>

    <!-- En el teléfono no cabe arriba con los otros dos botones. -->
    <select
      v-if="!unificadas && estaciones.length > 1"
      v-model.number="estacionId" @change="cambiarEstacion"
      aria-label="Estación"
      class="mb-3 min-h-11 w-full cursor-pointer rounded-xl bg-black/5 px-4 text-[16px] font-bold sm:hidden"
    >
      <option v-for="e in estaciones" :key="e.id" :value="e.id">{{ e.nombre }}</option>
    </select>

    <!-- Sin red lo dice la franja del marco; esto es que el servidor contesta mal. -->
    <p v-if="sinConexion && conexion && estaciones.length" role="alert" class="in-aviso in-aviso--mal mb-4 text-[18px]">
      No se pudo actualizar: pueden faltar comandas. Se vuelve a intentar solo.
    </p>
    <p v-if="avisoTablero" role="alert" class="in-aviso in-aviso--mal mb-4 text-[18px]">{{ avisoTablero }}</p>

    <p v-if="faltaToque" role="status" class="in-aviso in-aviso--ojo mb-4 text-[18px]">
      Toque la pantalla una vez para que suene cuando llegue un pedido.
    </p>

    <Esqueleto v-if="cargando" que="las comandas" :piezas="6" alto="15rem" class="md:grid-cols-2 xl:grid-cols-3" />

    <ErrorCarga v-else-if="!estaciones.length && sinConexion" titulo="No se pudieron cargar las comandas" @reintentar="sondear" />

    <div v-else class="lienzo">
    <div class="tablero grid grid-cols-1 items-start gap-4" :style="anchoColumnas">
      <section
        v-for="col in COLUMNAS" :key="col.clave" :aria-label="col.titulo"
        class="columna min-w-0 rounded-[20px] bg-black/[0.035] p-2.5 sm:p-3"
      >
        <header class="flex items-center gap-2 px-1.5 py-1">
          <span class="size-3 shrink-0 rounded-full" :class="col.punto" aria-hidden="true"></span>
          <h2 class="min-w-0 leading-tight font-extrabold tracking-[-0.01em]" :class="porColumna[col.clave].length ? 'text-[20px]' : 'text-[16px]'">{{ col.titulo }}</h2>
          <span class="ml-auto text-[21px] font-extrabold tabular-nums" :class="{ 'text-ajustes-texto-3': !porColumna[col.clave].length }">
            {{ porColumna[col.clave].length }}
          </span>
        </header>

        <TransitionGroup
          v-if="porColumna[col.clave].length" tag="div" name="comanda"
          class="tarjetas mt-2 grid items-start gap-3"
        >
          <!-- Rojo mientras haya novedades sin ver (SPEC-011). El borde grueso
               y el fondo son para que se distinga de un vistazo desde la
               distancia a la que se trabaja en una cocina. -->
          <article
            v-for="c in porColumna[col.clave]" :key="c.id"
            class="min-w-0 rounded-2xl p-4"
            :class="tieneNovedades(c) ? 'bg-red-50 ring-3 ring-red-600' : 'bg-white shadow-grupo'"
          >
            <div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
              <strong class="min-w-0 text-[30px] leading-[1.05] font-extrabold tracking-[-0.025em] break-words">{{ c.destino || c.mesa }}</strong>
              <span
                class="shrink-0 rounded-xl px-3 py-1 text-[21px] leading-tight font-extrabold tabular-nums"
                :class="colorTiempo(minutosDesde(c.creada))"
              >{{ tiempoLegible(minutosDesde(c.creada)) }}</span>
            </div>
            <p class="mt-1 text-[15px] text-ajustes-texto-2">
              Pedido #{{ c.pedido }}
              <!-- Unificado: dice de qué estación venía, salvo la principal -->
              <span
                v-if="unificadas && !c.estacion_por_defecto"
                class="ml-1.5 rounded-full bg-ajustes-suave px-2.5 py-0.5 font-bold text-panel-marca"
              >{{ c.estacion_nombre }}</span>
            </p>

            <!-- Dice QUÉ cambió, no que algo cambió. Un aviso genérico
                 obligaría al cocinero a comparar de memoria contra el papel. -->
            <div v-if="tieneNovedades(c)" class="mt-3 rounded-xl bg-red-700 p-3.5 text-white">
              <p class="mb-1.5 text-[15px] font-semibold">
                {{ c.novedades.length === 1 ? "Cambió el pedido" : "Cambios en el pedido" }}
              </p>
              <p v-for="n in c.novedades" :key="n.id" class="text-[20px] leading-snug font-bold">
                {{ n.descripcion }}
              </p>
              <button
                @click="confirmarVisto(c)"
                class="aj-pulsa mt-3 min-h-[52px] w-full rounded-xl bg-white text-[18px] font-extrabold text-red-800"
              >Visto</button>
            </div>

            <!-- Lo dijo el cliente sobre TODO el pedido (alergias): va antes de
                 los platos, en cada estación, para leerlo antes de empezar. -->
            <p v-if="c.comentario" class="mt-3 rounded-xl bg-amber-200 px-3.5 py-2.5 text-[21px] leading-snug font-extrabold break-words text-amber-950">
              <span class="block text-[15px] font-semibold">El cliente dice</span>{{ c.comentario }}
            </p>

            <ul class="mt-3 divide-y divide-ajustes-separador border-t border-ajustes-separador">
              <li v-for="(d, i) in c.detalles" :key="i" class="flex gap-2.5 py-2.5 text-[21px] leading-[1.2]">
                <span class="min-w-8 shrink-0 font-extrabold tabular-nums">{{ d.cantidad }}×</span>
                <div class="min-w-0 flex-1">
                  <span class="font-bold break-words">{{ d.nombre }}</span>
                  <!-- Una promoción trae lo que incluye (SPEC-023). Sin
                       ingredientes: la tarjeta se lee desde lejos, y cocina ya
                       sabe cómo se prepara cada cosa. Las cantidades van ya
                       multiplicadas: con 3 combos, cocina prepara 6
                       hamburguesas, y no debe tener que hacer la cuenta. -->
                  <div v-if="d.desglose?.length" class="mt-1">
                    <p v-if="d.cantidad > 1" class="text-[15px] font-semibold text-ajustes-texto-2">En total</p>
                    <ul>
                      <li v-for="(componente, j) in d.desglose" :key="j" class="py-0.5 text-[19px] leading-snug font-semibold">
                        <span class="tabular-nums">{{ componente[0] * d.cantidad }}×</span> {{ componente[1] }}
                      </li>
                    </ul>
                  </div>
                  <p v-if="d.observacion" class="mt-1 w-fit rounded-lg bg-amber-100 px-2 py-0.5 text-[19px] leading-snug font-extrabold break-words text-amber-950">
                    {{ d.observacion }}
                  </p>
                </div>
              </li>
            </ul>

            <button
              v-if="c.estado === 'pendiente'"
              @click="empezar(c)" :disabled="enCurso.has(c.id)"
              class="aj-boton mt-2 min-h-[60px] w-full px-3 text-[19px]"
            >Empezar</button>

            <button
              v-else-if="c.estado === 'en_preparacion'"
              @click="marcarComoLista(c)" :disabled="enCurso.has(c.id)"
              class="aj-boton mt-2 min-h-[60px] w-full bg-emerald-700 px-3 text-[19px] leading-tight whitespace-normal hover:bg-emerald-800"
            >Listo, avisar al mesero</button>

            <p
              v-else
              class="mt-2 rounded-xl bg-emerald-50 px-3 py-3.5 text-center text-[17px] font-bold text-emerald-900"
            >Esperando al mesero</p>

            <!-- Discreto a propósito: el botón grande de la tarjeta es otro. -->
            <BotonImprimir
              v-if="tieneImpresora(c)"
              papel="comanda" :id="c.id"
              class="mt-1 -mb-2 min-h-11 w-full rounded-xl text-[15px] font-semibold text-ajustes-texto-2"
            >Imprimir otra vez</BotonImprimir>
          </article>
        </TransitionGroup>

        <p v-else class="hidden px-1.5 pt-1 pb-2 text-[15px] text-ajustes-texto-2 md:block">Nada por ahora</p>
      </section>
    </div>
    </div>

    <HojaInterna
      :abierta="disponibilidadAbierta" titulo="Platos agotados" gris ancho="sm:max-w-lg"
      detalle="Lo que marque agotado deja de venderse en la carta de una vez."
      @cerrar="disponibilidadAbierta = false"
    >
      <div class="sticky top-0 z-10 -mx-5 bg-ajustes-fondo px-5 pt-0.5 pb-3">
        <input
          v-model="busquedaPlato" type="search" placeholder="Buscar plato" aria-label="Buscar plato"
          class="aj-campo min-h-12 bg-white"
        />
        <p
          v-if="avisoDisponibilidad" :role="avisoDisponibilidad.error ? 'alert' : 'status'"
          class="in-aviso mt-2" :class="avisoDisponibilidad.error ? 'in-aviso--mal' : 'in-aviso--bien'"
        >{{ avisoDisponibilidad.texto }}</p>
      </div>

      <ul class="in-tarjeta divide-y divide-ajustes-separador">
        <li v-for="plato in platosFiltrados" :key="plato.id" class="flex min-h-[60px] items-center gap-3 py-2 pr-2.5 pl-4">
          <span class="min-w-0 flex-1">
            <strong class="block text-[16px] leading-snug font-bold">{{ plato.nombre }}</strong>
            <span class="flex items-center gap-1.5 text-[14px]" :class="plato.disponible ? 'text-ajustes-texto-2' : 'font-bold text-alerta'">
              <span class="size-2 rounded-full" :class="plato.disponible ? 'bg-emerald-600' : 'bg-alerta'" aria-hidden="true"></span>
              {{ plato.disponible ? "Disponible" : "Agotado" }}
            </span>
          </span>
          <button
            @click="alternarDisponibilidad(plato)" :disabled="cambiando.has(plato.id)"
            :aria-label="`${plato.disponible ? 'Marcar agotado' : 'Volver a vender'}: ${plato.nombre}`"
            class="shrink-0 px-3.5" :class="plato.disponible ? 'aj-boton-suave' : 'aj-boton'"
          >{{ plato.disponible ? "Se agotó" : "Ya hay" }}</button>
        </li>
        <li v-if="!platosFiltrados.length" class="px-4 py-5 text-[15px] text-ajustes-texto-2">Ningún plato se llama así.</li>
      </ul>
    </HojaInterna>
  </MarcoInterno>
</template>

<style scoped>
/* Se mide el sitio que queda de verdad y no la ventana: en la misma tablet
   cambia según la barra lateral esté abierta o plegada. */
.lienzo { container-type: inline-size; }
.tarjetas { grid-template-columns: repeat(auto-fill, minmax(min(100%, 17rem), 1fr)); }
@container (min-width: 42rem) {
  .tablero {
    grid-template-columns: var(--dos);
    grid-template-rows: auto 1fr;
    transition: grid-template-columns 320ms var(--ease-suave);
  }
  /* Ocupa todo el alto: se ve dónde cae la comanda que sigue. */
  .columna:first-child { grid-row: span 2; min-height: calc(100dvh - var(--marco-cabecera) - 4rem); }
}
@container (min-width: 64rem) {
  .tablero { grid-template-columns: var(--tres); grid-template-rows: auto; }
  .columna, .columna:first-child { grid-row: auto; min-height: calc(100dvh - var(--marco-cabecera) - 4rem); }
}

/* La comanda nueva aparece; la que se va, se va sin estorbar. */
.comanda-enter-active { transition: opacity 200ms ease-out, transform 380ms var(--ease-resorte); }
.comanda-enter-from { opacity: 0; transform: translateY(12px); }
.comanda-move { transition: transform 380ms var(--ease-suave); }
@media (prefers-reduced-motion: reduce) {
  .comanda-enter-from { transform: none; }
  .comanda-move { transition: none; }
}
</style>
