<script setup>
/**
 * El visor 3D de un plato (SPEC-026, etapa 6; ADR-010): <model-viewer> envuelto, con la AR,
 * sus estados y la accesibilidad en español. Lo usan la hoja del cliente y la vista previa del
 * panel (etapa 7): el administrador ve lo mismo que verá el cliente.
 *
 * Quien lo usa lo carga con `defineAsyncComponent`, y este componente descarga la librería al
 * montarse (`cargarVisor3D`): nada de esto viaja con el menú (regla 3, R1).
 *
 * - Siempre a tamaño real en la mesa (decisión 7): `ar-scale="fixed"`. La escala real ya viene
 *   horneada en el archivo (ADR-011).
 * - Un dedo gira el plato y dos lo acercan; con `touch-action="none"` un deslizamiento sobre el
 *   visor gira el plato en vez de desplazar la hoja, que se desplaza arrastrando fuera de él.
 *   `max-camera-orbit` deja la cámara sobre el plano de la mesa: por defecto llegaría por debajo
 *   y mostraría el fondo abierto del escaneo.
 * - Sin `auto-rotate` (spec §2.8) ni `xr-environment`, que tiene problemas conocidos de luz.
 *   model-viewer no mira `prefers-reduced-motion`: con esa preferencia se apaga su animación que
 *   invita a girarlo.
 * - Si el equipo tiene AR lo dice model-viewer (D27): lo decide de forma asíncrona y sin evento
 *   (en Android espera a `isSessionSupported`), así que se observa la clase de la ranura de su
 *   botón, en su shadow root, y se lee `canActivateAR`. Depende del marcado interno de la 4.4.0,
 *   que va con versión exacta: el recorrido de `pruebas/spec-026/` lo cubre.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef } from "vue";
import {
  A11Y_ES, ETIQUETA_ANUNCIOS, MODOS_AR, cargarVisor3D, iosSinTamanoFijo, marcarArFallida,
} from "../lib/visor3d";

const props = defineProps({
  src: { type: String, required: true },
  // El USDZ propio, el plan B del iPhone (decisión 10). Sin él, el iPhone lo genera del GLB.
  iosSrc: { type: String, default: null },
  // La foto que se ve mientras carga. La ranura `poster` la reemplaza (la hoja pone ahí la
  // inicial cuando el plato no tiene foto).
  poster: { type: String, default: "" },
  alt: { type: String, required: true },
  // { verEnTuMesa, preparando, salir }: salen de la configuración (regla 10).
  textos: { type: Object, required: true },
});
// `cargado`: el modelo ya se ve. `con-ar` y `sin-ar`: si el equipo puede llevarlo a la mesa.
// `ar-fallida`: la cámara no se abrió, o el iPhone no pudo preparar el modelo. `error`: el
// modelo o la librería no cargaron.
const emit = defineEmits(["cargado", "con-ar", "sin-ar", "ar-fallida", "error"]);

const libreriaLista = ref(false);
const visor = useTemplateRef("visor");
const preparando = ref(false);

// D10: un iOS anterior a 15.5 no respeta el tamaño fijo con el USDZ generado; solo con uno
// propio. Con `ar` en falso, model-viewer no habilita el botón, y se ve el aviso con el QR.
const permiteAR = computed(() => !iosSinTamanoFijo() || Boolean(props.iosSrc));

const preferencia = matchMedia("(prefers-reduced-motion: reduce)");
const sinMovimiento = ref(preferencia.matches);
const alCambiarPreferencia = (evento) => { sinMovimiento.value = evento.matches; };

let observador = null;
let temporizador = null;
let desmontado = false;
// Pasó un segundo desde `load`: desde ahí un «no» también se avisa (antes podría ser que
// model-viewer todavía no decidió).
let decidido = false;
let ultimoAviso = null;
// Se está abriendo la AR desde el botón: un `ar-status: failed` solo cuenta en ese momento.
let abriendoAR = false;

function avisarAR(puede) {
  if (puede === ultimoAviso) return;
  ultimoAviso = puede;
  emit(puede ? "con-ar" : "sin-ar");
}

function revisarAR() {
  const puede = Boolean(visor.value?.canActivateAR);
  if (puede || decidido) avisarAR(puede);
}

function alCargar() {
  emit("cargado");
  revisarAR();
  clearTimeout(temporizador);
  temporizador = setTimeout(() => {
    decidido = true;
    revisarAR();
  }, 1000);
}

function alFallar(evento) {
  emit("error", evento.detail);
}

/**
 * En Android, un fallo de WebXR (por ejemplo, el permiso de la cámara negado) llega como
 * `ar-status: failed`. model-viewer bloquea entonces WebXR hasta recargar la página, y aquí se
 * marca igual para toda la visita (D28). El evento solo se toma mientras se abre la AR desde el
 * botón: model-viewer también lo lanza si `ar` pasa a falso, y eso no es un fallo de la cámara.
 */
function alCambiarEstadoAR(evento) {
  if (evento.detail?.status !== "failed" || !abriendoAR) return;
  marcarArFallida();
  emit("ar-fallida");
}

/**
 * «Ver en tu mesa», en el mismo toque. El clic no sigue hasta el contenedor de la ranura, que
 * llamaría `activateAR()` otra vez sin atrapar su error; la ranura se sigue mostrando u
 * ocultando sola.
 */
async function abrirAR() {
  if (preparando.value) return;
  preparando.value = true;
  abriendoAR = true;
  try {
    await visor.value.activateAR();
  } catch {
    // En el iPhone no se pudo preparar el USDZ: model-viewer no avisa con `ar-status`.
    emit("ar-fallida");
  } finally {
    abriendoAR = false;
    preparando.value = false;
  }
}

async function preparar() {
  try {
    await cargarVisor3D();
  } catch (error) {
    if (!desmontado) emit("error", error);
    return;
  }
  if (desmontado) return;
  libreriaLista.value = true;
  await nextTick();
  const elemento = visor.value;
  if (!elemento) return;
  // model-viewer trae su región de anuncios con «Live announcements», en inglés, y `a11y` no
  // la cambia. Su shadow root es abierto.
  elemento.shadowRoot?.querySelector('[role="region"]')?.setAttribute("aria-label", ETIQUETA_ANUNCIOS);
  const ranura = elemento.shadowRoot?.querySelector(".slot.ar-button");
  if (ranura) {
    observador = new MutationObserver(revisarAR);
    observador.observe(ranura, { attributes: true, attributeFilter: ["class"] });
  }
  revisarAR();
}

onMounted(() => {
  preferencia.addEventListener("change", alCambiarPreferencia);
  preparar();
});

onBeforeUnmount(() => {
  desmontado = true;
  observador?.disconnect();
  clearTimeout(temporizador);
  preferencia.removeEventListener("change", alCambiarPreferencia);
});

// La vista previa del panel (etapa 7) mide el modelo y le pone cotas: necesita el elemento.
defineExpose({ elemento: visor });
</script>

<template>
  <div class="relative h-full w-full min-w-0">
    <!-- `:host` trae 300 × 150 px fijos: el tamaño lo da el contenedor de la hoja. -->
    <model-viewer
      v-if="libreriaLista"
      ref="visor"
      :src="src"
      :ios-src.attr="iosSrc"
      :alt="alt"
      loading="eager"
      camera-controls
      touch-action="none"
      max-camera-orbit="auto 90deg auto"
      shadow-intensity="1"
      :ar="permiteAR"
      :ar-modes="MODOS_AR"
      ar-scale="fixed"
      ar-placement="floor"
      ar-usdz-max-texture-size="2048"
      :interaction-prompt="sinMovimiento ? 'none' : 'auto'"
      :a11y.attr="A11Y_ES"
      class="block h-full w-full"
      style="--progress-bar-color: var(--color-marca)"
      @load="alCargar"
      @error="alFallar"
      @ar-status="alCambiarEstadoAR"
    >
      <!-- Mientras carga, la foto (o lo que ponga quien lo usa), con la barra de progreso de
           model-viewer encima (A10). -->
      <div slot="poster" aria-hidden="true" class="h-full w-full">
        <slot name="poster">
          <img v-if="poster" :src="poster" alt="" class="h-full w-full object-cover" />
        </slot>
      </div>

      <button
        slot="ar-button"
        type="button"
        :aria-busy="preparando"
        class="absolute bottom-3 left-1/2 flex min-h-12 w-max max-w-[calc(100%-2rem)] -translate-x-1/2 cursor-pointer items-center justify-center gap-2 rounded-full bg-marca px-6 py-2 text-center text-[13px] leading-tight font-semibold tracking-[0.08em] text-balance text-lienzo uppercase shadow-lg aria-busy:opacity-85"
        @click.stop.prevent="abrirAR"
      >
        <!-- El plato sobre la mesa: un cubo sobre un plano. -->
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" class="shrink-0">
          <path
            d="M12 3.5l6 3.25v6.5L12 16.5l-6-3.25v-6.5zM6 6.75l6 3.25 6-3.25M12 10v6.5M3 19.5h18"
            fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"
          />
        </svg>
        {{ preparando ? textos.preparando : textos.verEnTuMesa }}
      </button>

      <!-- Dentro de la cámara, en Android (WebXR). model-viewer le pone el clic. -->
      <button
        slot="exit-webxr-ar-button"
        type="button"
        class="absolute top-[max(1rem,env(safe-area-inset-top))] right-4 min-h-11 cursor-pointer rounded-full bg-lienzo px-5 text-[13px] font-semibold tracking-[0.08em] text-marca uppercase shadow-lg"
      >{{ textos.salir }}</button>

      <!-- Para la vista previa del panel: las cotas de la caja medida (etapa 7). -->
      <slot />
    </model-viewer>

    <!-- Mientras llega la librería: la misma foto, con una barra que avisa que algo carga. -->
    <div v-else aria-hidden="true" class="h-full w-full">
      <slot name="poster">
        <img v-if="poster" :src="poster" alt="" class="h-full w-full object-cover" />
      </slot>
      <div class="absolute inset-x-0 top-0 h-1 animate-pulse bg-marca"></div>
    </div>
  </div>
</template>
