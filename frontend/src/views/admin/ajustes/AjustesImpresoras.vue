<script setup>
/**
 * Ajustes › Impresoras (SPEC-028 §A).
 *
 * El orden de la pantalla es el orden en que se arma: primero el computador
 * que imprime, luego las impresoras, luego quién imprime dónde. Mientras
 * falte algo, una guía arriba dice en qué paso va y trae el ÚNICO botón que
 * hace falta tocar; lo que todavía no se puede usar no se muestra.
 *
 * Aquí no hay «Guardar cambios»: cada cosa se guarda al tocarla, como en
 * Estaciones. La sección se refresca sola cada diez segundos, que es como
 * se nota que una impresora se quedó sin papel o que el computador volvió.
 */
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import {
  borrarImpresora, descartarTrabajo, guardarImpresora, guardarLugarCaja, guardarLugarEstacion,
  listarFallidos, listarImpresoras, listarPuentes, obtenerLugares, probarImpresora,
  quitarPuente, reintentarTrabajo,
} from "../../../api/impresion";
import { obtenerConfiguracionPublica } from "../../../api/configuracion";
import { preguntar } from "../../../lib/ajustes";
import { PAPELES_CAJA, errorDe, haceCuanto } from "../../../lib/impresoras";
import AjustesAviso from "../../../components/ajustes/AjustesAviso.vue";
import AjustesFila from "../../../components/ajustes/AjustesFila.vue";
import AjustesGrupo from "../../../components/ajustes/AjustesGrupo.vue";
import AjustesInterruptor from "../../../components/ajustes/AjustesInterruptor.vue";
import AsistenteImpresora from "../../../components/ajustes/impresoras/AsistenteImpresora.vue";
import ConectarComputador from "../../../components/ajustes/impresoras/ConectarComputador.vue";
import EstadoPunto from "../../../components/ajustes/impresoras/EstadoPunto.vue";
import HojaImpresoras from "../../../components/ajustes/impresoras/HojaImpresoras.vue";
import LugarEstacion from "../../../components/ajustes/impresoras/LugarEstacion.vue";
import PapelFallido from "../../../components/ajustes/impresoras/PapelFallido.vue";
import TarjetaImpresora from "../../../components/ajustes/impresoras/TarjetaImpresora.vue";

const puentes = ref([]);
const impresoras = ref([]);
const lugares = ref({ estaciones: [], caja: { impresora: null, papeles: {} } });
const fallidos = ref([]);
const unificadas = ref(false);
const cargando = ref(true);
const errorCarga = ref("");
const ahora = ref(Date.now());

const mensaje = ref(null);
let temporizadorMensaje = null;
function avisar(texto, error = false) {
  clearTimeout(temporizadorMensaje);
  mensaje.value = { texto, error };
  temporizadorMensaje = setTimeout(() => (mensaje.value = null), error ? 6000 : 3500);
}

/* --- Carga y refresco ----------------------------------------------------- */

/** Lo que cambia solo, sin que nadie toque esta pantalla. */
async function refrescar() {
  const [p, i, f] = await Promise.all([listarPuentes(), listarImpresoras(), listarFallidos()]);
  puentes.value = p;
  impresoras.value = i;
  fallidos.value = f;
  ahora.value = Date.now();
}

async function cargar() {
  errorCarga.value = "";
  try {
    const [l, c] = await Promise.all([
      obtenerLugares(),
      obtenerConfiguracionPublica().catch(() => ({})),
      refrescar(),
    ]);
    lugares.value = l;
    unificadas.value = c["estaciones-unificadas"] === true;
  } catch (e) {
    errorCarga.value = errorDe(e, "No se pudieron cargar las impresoras.");
  } finally {
    cargando.value = false;
  }
}

/** Después de un cambio propio: si el refresco falla, el siguiente lo arregla. */
const refrescarSinRuido = () => refrescar().catch(() => {});

let sondeo = null;
onMounted(() => {
  cargar();
  sondeo = setInterval(() => {
    if (!document.hidden && !cargando.value && !errorCarga.value) refrescarSinRuido();
  }, 10000);
});
onBeforeUnmount(() => {
  clearInterval(sondeo);
  clearTimeout(temporizadorMensaje);
});

/* --- La guía: qué falta, en orden ------------------------------------------ */

const lugaresConPapel = computed(() => {
  const lista = lugares.value.estaciones.filter((e) => e.impresora).map((e) => ({ nombre: e.nombre, impresora: e.impresora }));
  if (lugares.value.caja.impresora) lista.push({ nombre: "Caja", impresora: lugares.value.caja.impresora });
  return lista;
});
const usadaEn = (id) => lugaresConPapel.value.filter((l) => l.impresora === id).map((l) => l.nombre);
const nombresLugares = computed(() => [...lugares.value.estaciones.map((e) => e.nombre), "Caja"]);

const pasos = computed(() => [
  {
    titulo: "Conecte el computador que imprime", hecho: puentes.value.length > 0,
    texto: "MenúFlow funciona en internet y no alcanza a ver sus impresoras. Un computador del restaurante las conecta.",
    boton: "Conectar un computador", accion: abrirConectar,
  },
  {
    titulo: "Agregue una impresora", hecho: impresoras.value.length > 0,
    texto: "Escójala de la lista que encuentra el computador e imprima una prueba.",
    boton: "Agregar impresora", accion: abrirNueva,
  },
  {
    titulo: "Diga quién imprime dónde", hecho: lugaresConPapel.value.length > 0,
    texto: "Escoja la impresora de la cocina, del bar o de la caja.",
    boton: "Escoger lugares", accion: irALugares,
  },
]);
const pasoActual = computed(() => pasos.value.findIndex((p) => !p.hecho));

const seccionLugares = ref(null);
function irALugares() {
  seccionLugares.value?.scrollIntoView({ behavior: "smooth", block: "start" });
  seccionLugares.value?.focus({ preventScroll: true });
}

/* --- Hojas ------------------------------------------------------------------ */

const hojaConectar = ref(false);
const hojaImpresora = ref(false);
const editada = ref(null);

function abrirConectar() {
  hojaConectar.value = true;
}
function abrirNueva() {
  editada.value = null;
  hojaImpresora.value = true;
}
function abrirEditar(impresora) {
  editada.value = impresora;
  hojaImpresora.value = true;
}
function alConectar(lista) {
  puentes.value = lista;
  refrescarSinRuido();
}
function seguirConImpresora() {
  hojaConectar.value = false;
  abrirNueva();
}
function alTerminar(impresora) {
  hojaImpresora.value = false;
  if (impresora && !usadaEn(impresora.id).length) {
    avisar(`«${impresora.nombre}» quedó guardada. Ahora diga qué lugar imprime en ella.`);
  } else {
    avisar("Impresora guardada.");
  }
}

/* --- Computadores ----------------------------------------------------------- */

async function quitarComputador(puente) {
  const si = await preguntar({
    titulo: `¿Quitar «${puente.nombre}»?`,
    texto: "Lo que se imprime desde ese computador deja de salir. Para volver a usarlo tendrá que conectarlo con un número nuevo.",
    aceptar: "Quitar computador", cancelar: "Dejarlo",
  });
  if (!si) return;
  try {
    await quitarPuente(puente.id);
    puentes.value = puentes.value.filter((p) => p.id !== puente.id);
    avisar(`«${puente.nombre}» ya no imprime.`);
    refrescarSinRuido();
  } catch (e) {
    avisar(errorDe(e, "No se pudo quitar el computador."), true);
  }
}

/* --- Impresoras ------------------------------------------------------------- */

const puenteDe = (impresora) => puentes.value.find((p) => p.id === impresora.puente) ?? null;
const ocupadas = reactive(new Set()); // ids de impresoras o papeles en camino

async function probar(impresora) {
  ocupadas.add(`i${impresora.id}`);
  try {
    await probarImpresora(impresora.id);
    avisar(puenteDe(impresora)?.conectado
      ? `Prueba enviada a «${impresora.nombre}». Mire si sale el papel.`
      : "El computador está sin conexión: la prueba sale cuando vuelva.");
    setTimeout(refrescarSinRuido, 4000);
  } catch (e) {
    avisar(errorDe(e, "No se pudo mandar la prueba."), true);
  } finally {
    ocupadas.delete(`i${impresora.id}`);
  }
}

async function encender(impresora, activa) {
  impresora.activa = activa;
  try {
    Object.assign(impresora, await guardarImpresora(impresora.id, { activa }));
    avisar(activa ? `«${impresora.nombre}» encendida.` : `«${impresora.nombre}» apagada: no imprime nada.`);
  } catch (e) {
    impresora.activa = !activa;
    avisar(errorDe(e, "No se pudo cambiar."), true);
  }
}

async function borrar(impresora) {
  const usos = usadaEn(impresora.id);
  const si = await preguntar({
    titulo: `¿Borrar «${impresora.nombre}»?`,
    texto: usos.length
      ? `La usa ${usos.join(", ")}: se queda sin impresora hasta que escoja otra.`
      : "Podrá agregarla de nuevo cuando quiera.",
    aceptar: "Borrar impresora", cancelar: "Dejarla",
  });
  if (!si) return;
  try {
    await borrarImpresora(impresora.id);
    impresoras.value = impresoras.value.filter((i) => i.id !== impresora.id);
    avisar(`«${impresora.nombre}» borrada.`);
    lugares.value = await obtenerLugares();
  } catch (e) {
    avisar(errorDe(e, "No se pudo borrar la impresora."), true);
  }
}

/* --- Quién imprime dónde ----------------------------------------------------- */

async function guardarEstacion(estacion, datos) {
  const antes = { impresora: estacion.impresora, usa_pantalla: estacion.usa_pantalla };
  Object.assign(estacion, datos);
  try {
    await guardarLugarEstacion(estacion.id, datos);
    const cual = impresoras.value.find((i) => i.id === datos.impresora)?.nombre;
    avisar(cual ? `${estacion.nombre} imprime en «${cual}».` : `${estacion.nombre} usa solo la pantalla.`);
  } catch (e) {
    Object.assign(estacion, antes);
    avisar(errorDe(e, "No se pudo guardar."), true);
  }
}

async function guardarCaja(datos, aviso) {
  const { caja } = lugares.value;
  const antes = { impresora: caja.impresora, papeles: caja.papeles };
  Object.assign(caja, datos);
  try {
    await guardarLugarCaja(datos);
    avisar(aviso);
  } catch (e) {
    Object.assign(caja, antes);
    avisar(errorDe(e, "No se pudo guardar."), true);
  }
}

function cambiarImpresoraCaja(evento) {
  const impresora = Number(evento.target.value) || null;
  const cual = impresoras.value.find((i) => i.id === impresora)?.nombre;
  guardarCaja({ impresora }, cual ? `Caja imprime en «${cual}».` : "Caja se quedó sin impresora.");
}

/** Se manda el juego completo de papeles: así no depende de si la API mezcla o reemplaza. */
function cambiarPapel(papel, sale) {
  guardarCaja(
    { papeles: { ...lugares.value.caja.papeles, [papel.clave]: sale } },
    sale ? `${papel.nombre} sale solo.` : `${papel.nombre} sale solo si lo piden.`,
  );
}

/* --- Papeles que no salieron --------------------------------------------------- */

async function conPapel(trabajo, accion, exito) {
  ocupadas.add(`t${trabajo.id}`);
  try {
    await accion();
    fallidos.value = fallidos.value.filter((t) => t.id !== trabajo.id);
    avisar(exito);
  } catch (e) {
    avisar(errorDe(e, "No se pudo. Intente de nuevo."), true);
    refrescarSinRuido();
  } finally {
    ocupadas.delete(`t${trabajo.id}`);
  }
}

function reintentar(trabajo, otra) {
  const cual = impresoras.value.find((i) => i.id === (otra ?? trabajo.impresora))?.nombre;
  conPapel(trabajo, () => reintentarTrabajo(trabajo.id, otra), cual ? `Va otra vez para «${cual}».` : "Va otra vez para la impresora.");
}

async function descartar(trabajo) {
  const si = await preguntar({
    titulo: "¿Descartar este papel?",
    texto: "Ya no se va a imprimir. El pedido o la venta no se borran.",
    aceptar: "Descartar", cancelar: "Dejarlo",
  });
  if (si) conPapel(trabajo, () => descartarTrabajo(trabajo.id), "Papel descartado.");
}
</script>

<template>
  <div class="flex flex-col gap-8">
    <AjustesAviso :mensaje="mensaje" />

    <div v-if="cargando" class="flex flex-col gap-3" aria-busy="true" aria-label="Cargando">
      <div v-for="n in 3" :key="n" class="h-20 animate-pulse rounded-grupo bg-white/70 shadow-grupo" />
    </div>

    <div v-else-if="errorCarga" class="rounded-grupo bg-white p-5 shadow-grupo">
      <p role="alert" class="font-bold text-alerta">{{ errorCarga }}</p>
      <button type="button" class="aj-boton-suave mt-3" @click="cargar">Volver a intentar</button>
    </div>

    <template v-else>
      <!-- ===== La guía: solo mientras falte algo ===== -->
      <section v-if="pasoActual !== -1" aria-label="Pasos para empezar a imprimir">
        <ol class="divide-y divide-ajustes-separador overflow-hidden rounded-grupo bg-white shadow-grupo">
          <li
            v-for="(p, i) in pasos" :key="p.titulo" :aria-current="i === pasoActual ? 'step' : undefined"
            class="flex gap-3.5 px-4 sm:px-5" :class="i === pasoActual ? 'py-5' : 'items-center py-3.5'"
          >
            <span
              class="grid size-8 shrink-0 place-items-center rounded-full text-[15px] font-extrabold" aria-hidden="true"
              :class="p.hecho ? 'bg-ajustes-suave text-panel-marca' : i === pasoActual ? 'bg-panel-marca text-white' : 'bg-ajustes-chip text-ajustes-texto-3'"
            >
              <svg v-if="p.hecho" class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7" /></svg>
              <template v-else>{{ i + 1 }}</template>
            </span>
            <div class="min-w-0 flex-1">
              <p class="leading-snug font-bold" :class="i === pasoActual ? 'pt-0.5 text-[18px] font-extrabold tracking-[-0.01em]' : 'text-[15px] text-ajustes-texto-3'">
                {{ p.titulo }}<span v-if="p.hecho" class="sr-only"> (listo)</span>
              </p>
              <template v-if="i === pasoActual">
                <p class="mt-1 max-w-[36rem] text-[15px] leading-normal text-ajustes-texto-2">{{ p.texto }}</p>
                <button type="button" class="aj-boton mt-4 min-h-12 w-full sm:w-auto" @click="p.accion">{{ p.boton }}</button>
              </template>
            </div>
          </li>
        </ol>
      </section>

      <!-- ===== Papeles que no salieron: lo urgente, arriba ===== -->
      <AjustesGrupo
        v-if="fallidos.length" titulo="Papeles que no salieron"
        ayuda="Revise la impresora y toque «Reintentar». Los pedidos y las ventas están guardados: solo falta el papel."
      >
        <PapelFallido
          v-for="t in fallidos" :key="t.id" :trabajo="t" :impresoras="impresoras" :ahora="ahora" :ocupado="ocupadas.has(`t${t.id}`)"
          @reintentar="reintentar(t, $event)" @descartar="descartar(t)"
        />
      </AjustesGrupo>

      <!-- ===== Computador que imprime ===== -->
      <AjustesGrupo
        v-if="puentes.length" titulo="Computador que imprime"
        ayuda="MenúFlow funciona en internet y no alcanza a ver sus impresoras: este computador las conecta. Déjelo encendido mientras el restaurante esté abierto."
      >
        <template #accion>
          <button type="button" class="aj-boton-claro px-3 text-panel-marca" @click="abrirConectar">Conectar otro</button>
        </template>
        <div v-for="p in puentes" :key="p.id" class="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-3 sm:px-5">
          <div class="min-w-0 flex-1 basis-44">
            <p class="text-[16px] leading-snug font-bold break-words">{{ p.nombre }}</p>
            <p v-if="p.conectado" class="text-[13px] text-ajustes-texto-3">{{ p.sistema }}</p>
            <p v-else class="text-[13px] leading-snug text-ajustes-texto-2">
              Se vio {{ haceCuanto(p.visto_en, ahora) }}. Revise que esté encendido, con internet y con el programa abierto.
            </p>
          </div>
          <EstadoPunto :tono="p.conectado ? 'bien' : 'mal'" :texto="p.conectado ? 'Conectado' : 'Sin conexión'" />
          <button type="button" class="aj-boton-claro px-3 text-alerta" :aria-label="`Quitar el computador ${p.nombre}`" @click="quitarComputador(p)">Quitar</button>
        </div>
      </AjustesGrupo>

      <!-- ===== Impresoras ===== -->
      <AjustesGrupo v-if="impresoras.length" titulo="Impresoras" sin-tarjeta>
        <template v-if="puentes.length" #accion>
          <button type="button" class="aj-boton-suave px-4" @click="abrirNueva">+ Agregar impresora</button>
        </template>
        <div class="grid grid-cols-[repeat(auto-fill,minmax(min(100%,18rem),1fr))] gap-3">
          <TarjetaImpresora
            v-for="i in impresoras" :key="i.id"
            :impresora="i" :puente="puenteDe(i)" :lugares="usadaEn(i.id)" :ocupada="ocupadas.has(`i${i.id}`)"
            @probar="probar(i)" @editar="abrirEditar(i)" @encender="encender(i, $event)" @borrar="borrar(i)"
          />
        </div>
      </AjustesGrupo>

      <!-- ===== Quién imprime dónde ===== -->
      <div v-if="impresoras.length" ref="seccionLugares" tabindex="-1" class="flex scroll-mt-[calc(var(--aj-cabecera,4.5rem)+1rem)] flex-col gap-8 outline-none!">
        <AjustesGrupo
          titulo="Quién imprime dónde"
          ayuda="Escoja si cada lugar ve los pedidos en la pantalla, en papel o en los dos. Si la impresora falla, el pedido vuelve a salir en la pantalla: no se pierde ninguno."
        >
          <p v-if="unificadas" class="bg-[#FFF8E8] px-4 py-3 text-[14px] leading-snug sm:px-5">
            <strong>Las estaciones están unificadas:</strong> todo llega a la estación por defecto y sale en su impresora.
            Para que cada lugar imprima lo suyo, apague «Unificar estaciones» en Operación.
          </p>
          <LugarEstacion
            v-for="e in lugares.estaciones" :key="e.id" :estacion="e" :impresoras="impresoras"
            @guardar="guardarEstacion(e, $event)"
          />
          <p v-if="!lugares.estaciones.length" class="px-5 py-4 text-[15px] text-ajustes-texto-2">Todavía no hay estaciones. Se crean en la sección Estaciones.</p>
        </AjustesGrupo>

        <AjustesGrupo titulo="Caja" ayuda="Lo que esté en «Sí» sale solo. Lo demás se puede imprimir a mano cuando haga falta.">
          <AjustesFila etiqueta="Impresora de caja" para="impresora-caja">
            <select id="impresora-caja" :value="lugares.caja.impresora ?? ''" class="aj-campo font-semibold" @change="cambiarImpresoraCaja">
              <option value="">Ninguna</option>
              <option v-for="i in impresoras" :key="i.id" :value="i.id">{{ i.nombre }}{{ i.activa ? "" : " (apagada)" }}</option>
            </select>
          </AjustesFila>
          <template v-if="lugares.caja.impresora">
            <AjustesFila v-for="p in PAPELES_CAJA" :key="p.clave" :etiqueta="p.nombre" :ayuda="p.detalle" en-linea v-slot="{ describe }">
              <AjustesInterruptor
                :model-value="!!lugares.caja.papeles?.[p.clave]" :etiqueta="`${p.nombre} sale solo`" :aria-describedby="describe"
                @update:model-value="cambiarPapel(p, $event)"
              />
            </AjustesFila>
          </template>
        </AjustesGrupo>
      </div>
    </template>

    <HojaImpresoras :abierta="hojaConectar" titulo="Conectar un computador" @cerrar="hojaConectar = false">
      <ConectarComputador :conocidos="puentes" :hay-impresoras="impresoras.length > 0" @conectado="alConectar" @seguir="seguirConImpresora" @cerrar="hojaConectar = false" />
    </HojaImpresoras>
    <HojaImpresoras :abierta="hojaImpresora" :titulo="editada ? 'Cambiar impresora' : 'Agregar impresora'" @cerrar="hojaImpresora = false">
      <AsistenteImpresora
        :impresora="editada" :puentes="puentes" :impresoras="impresoras" :lugares="nombresLugares"
        @cambio="refrescarSinRuido" @listo="alTerminar"
      />
    </HojaImpresoras>
  </div>
</template>
