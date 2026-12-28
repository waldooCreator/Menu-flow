<script>
import { reactive } from "vue";

// Avisos cortos («Mesa 7 ya pidió a cocina»). Del módulo y no del componente:
// cambiar de pantalla no debe borrar uno que apenas salió.
const avisos = reactive([]); // [{ id, texto, tipo: "bien" | "mal" }]
let siguienteAviso = 1;
// Token con el que la API respondió 403: con ESA sesión no se vuelve a
// preguntar. Otra persona que entra en el mismo aparato sí se averigua.
let tokenSinPermiso = null;
</script>

<script setup>
/**
 * Aviso en vivo de los llamados de las mesas (SPEC-027 §4, SPEC-028 B), para
 * el personal.
 *
 * Vive en el marco interno, así que acompaña al mesero en TODAS sus
 * pantallas: está tomando un pedido o cobrando y aun así se entera. Consulta
 * `/api/llamados/` cada 3 s; el aviso al teléfono bloqueado va aparte, por
 * Web Push.
 *
 * - Un llamado PARA MÍ ocupa toda la pantalla, suena y vibra sin parar hasta
 *   responder «Voy en camino» (el cliente lo ve en su teléfono) o «Ya los
 *   atendí». Nunca deja al mesero sin salida: «Recordarme luego» la baja a una
 *   tarjeta que sigue recordando, más suave, cada 30 s.
 * - Lo que ya respondí queda en una tarjeta pequeña con «Ya los atendí».
 * - Los que llegan a caja porque ningún mesero respondió son una tarjeta
 *   normal que suena una vez.
 *
 * A quien no tiene el permiso `servicio.llamados` (cocina, un vigilante de
 * mesas…) no se le consulta nada.
 *
 * Debajo va la tarjeta verde de los pedidos listos para recoger (SPEC-028): en
 * la misma pila, así las dos se acomodan sin taparse.
 *
 * También pinta los avisos cortos que cualquier pantalla pida con el evento
 * `menuflow:aviso` `{texto, tipo}`: comparten sitio y así nunca se tapan.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, useTemplateRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  llamados, minimizados, ocultos, consultarLlamados, olvidarLlamados,
  irEnCamino, cerrarLlamado, esperando, esMiLlamado, loLlevo, emitir,
} from "../lib/llamados";
import { audioListo, callar, desbloquearAudio, tonoSuave, tonoUrgente } from "../lib/sonido";
import { enumerar, listos, marcarLeidas, usarPedidosListos } from "../lib/pedidosListos";
import TarjetaListos from "./TarjetaListos.vue";
import { conexion } from "../api/cliente";
import { bloquearScroll, liberarScroll } from "../lib/bloqueoScroll";
import { useAuthStore } from "../stores/auth";

const CADA_TIMBRE_MS = 2800;
const CADA_RECORDATORIO_MS = 30_000;
// La alerta cae encima de lo que el mesero estaba tocando: un dedo que ya iba
// bajando no puede responder por él.
const ESPERA_ANTES_DE_TOCAR_MS = 500;

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();

const ahora = ref(Date.now());
const anuncio = ref(""); // para el lector de pantalla
// El perfil ya dice si puede: no se le pregunta al servidor lo que se sabe. El
// 403 queda de respaldo, para un perfil viejo o un permiso recién quitado.
const permitido = computed(() => auth.puede("servicio.llamados"));
const sinPermiso = () => !permitido.value || (tokenSinPermiso !== null && tokenSinPermiso === auth.token);

/* --- Consulta -------------------------------------------------------------- */

let temporizador = null;

async function cargar() {
  if (sinPermiso() || !auth.autenticado || document.hidden) return;
  try {
    const nuevos = await consultarLlamados();
    if (!nuevos.length) return;
    const ajenos = nuevos.filter((l) => !esMiLlamado(l));
    if (ajenos.length) {
      anuncio.value = ajenos.map((l) => `${nombreMesa(l)} ${queQuiere(l)}`).join(". ");
      // Con la alerta grande sonando, el tono suave solo estorbaría.
      if (!urgente.value) tonoSuave();
    }
    // El salón, si está abierto, se recarga ya en vez de esperar su turno.
    emitir("menuflow:llamado-nuevo");
  } catch (e) {
    if (e.response?.status === 403) {
      tokenSinPermiso = auth.token;
      detener();
      olvidarLlamados();
    }
    // Cualquier otro fallo (red, 401 que ya cierra sesión) se reintenta solo.
  }
}

/* --- Textos ------------------------------------------------------------------ */

const queQuiere = (l) => (l.motivo === "cuenta" ? "pide la cuenta" : "llama al mesero");

/** Una mesa llamada solo «7» se dice «Mesa 7»; «Barra 3» o «VIP» van tal cual. */
const nombreMesa = (l) => (/^\d+$/.test(l.mesa_nombre.trim()) ? `Mesa ${l.mesa_nombre.trim()}` : l.mesa_nombre);
const teSolicitan = (l) => (/^mesa\b/i.test(nombreMesa(l)) ? "Te solicitan en la" : "Te solicitan en");

function haceCuanto(iso) {
  const s = Math.floor((ahora.value - new Date(iso).getTime()) / 1000);
  if (!(s >= 10)) return "ahora mismo"; // también si los relojes no coinciden
  if (s < 60) return `hace ${s} s`;
  return `hace ${Math.floor(s / 60)} min`;
}

function detalleTarjeta(l) {
  if (loLlevo(l)) return l.motivo === "cuenta" ? "Pidió la cuenta · ya sabe que usted va" : "El cliente ya sabe que usted va";
  const espera = haceCuanto(l.creado);
  if (esMiLlamado(l)) return `Es para usted · ${espera}`;
  return l.destinatario_nombre
    ? `${l.destinatario_nombre} no ha respondido · ${espera}`
    : `Sin mesero disponible · ${espera}`;
}

/* --- Alerta a pantalla completa -------------------------------------------------- */

const urgentes = computed(() =>
  llamados.value.filter((l) => esMiLlamado(l) && esperando(l) && !minimizados.has(l.id)),
);
const urgente = computed(() => urgentes.value[0] ?? null);
const otrasUrgentes = computed(() => urgentes.value.slice(1).map(nombreMesa));

const dialogo = useTemplateRef("dialogo");
const titulo = useTemplateRef("titulo");
// Lo que se ve. Va aparte de `urgente` para que, al responder, el texto no
// desaparezca antes de que la alerta termine de irse.
const mostrado = shallowRef(null);
const saliendo = ref(false);
const lista = ref(false); // ya se puede tocar
const fallo = ref({ id: null, texto: "" });
let bloqueada = false;
let relojSalida = null;
let relojLista = null;
let timbre = null;

/**
 * `<dialog>` nativo con showModal(): queda por encima de cualquier otra hoja
 * abierta, encierra el foco y, al cerrarse, lo devuelve a donde estaba (la
 * casilla del efectivo recibido, por ejemplo).
 */
async function presentar() {
  lista.value = false;
  clearTimeout(relojLista);
  relojLista = setTimeout(() => (lista.value = true), ESPERA_ANTES_DE_TOCAR_MS);
  await nextTick();
  const el = dialogo.value;
  if (!el || !mostrado.value) return;
  if (!el.open) el.showModal();
  if (!bloqueada) {
    bloquearScroll();
    bloqueada = true;
  }
  // El foco va al título y NO al botón: un Enter que ya venía en camino no
  // debe responder solo.
  titulo.value?.focus({ preventScroll: true });
}

function retirar() {
  clearTimeout(relojSalida);
  mostrado.value = null;
  saliendo.value = false;
  if (dialogo.value?.open) dialogo.value.close();
  if (bloqueada) {
    liberarScroll();
    bloqueada = false;
  }
}

function sonarAlerta() {
  if (!document.hidden) tonoUrgente();
}

function empezarTimbre() {
  if (timbre) return;
  sonarAlerta();
  timbre = setInterval(sonarAlerta, CADA_TIMBRE_MS);
}

function pararTimbre() {
  if (!timbre) return;
  clearInterval(timbre);
  timbre = null;
  callar();
}

function atenderUrgente(l, antes) {
  if (l) {
    clearTimeout(relojSalida);
    saliendo.value = false;
    const otro = l.id !== mostrado.value?.id || !antes;
    mostrado.value = l;
    if (otro) presentar();
    empezarTimbre();
  } else {
    pararTimbre();
    if (mostrado.value && !saliendo.value) {
      saliendo.value = true;
      relojSalida = setTimeout(retirar, 180);
    }
  }
}

watch(urgente, atenderUrgente);

function minimizar() {
  if (urgente.value) minimizados.add(urgente.value.id);
}

/** El navegador también cierra el diálogo por su cuenta (Escape, atrás). */
function alCerrarse() {
  if (mostrado.value && !saliendo.value) minimizar();
}

async function responderAlerta(accion) {
  if (!lista.value || !urgente.value) return;
  await responder(urgente.value, accion);
}

/* --- Responder ------------------------------------------------------------------- */

async function responder(l, accion) {
  fallo.value = { id: null, texto: "" };
  const r = await accion(l);
  if (r.ok) return;
  // Con la alerta de vuelta en pantalla el error va en ella: debajo no se vería.
  if (!r.conflicto && urgente.value?.id === l.id) fallo.value = { id: l.id, texto: r.mensaje };
  else avisar(r.conflicto ? `${nombreMesa(l)}: ${r.mensaje}` : r.mensaje, r.conflicto ? "bien" : "mal");
}

/* --- Pedidos listos ------------------------------------------------------------------ */

const { anuncio: anuncioListos } = usarPedidosListos(
  // Con la pestaña atrás la roja no suena: ahí no hay a quién cederle.
  () => urgente.value !== null && !document.hidden,
);

async function irPorListos(ids) {
  const nombres = enumerar(listos.value.filter((g) => g.ids.some((id) => ids.includes(id))).map((g) => g.destino));
  if (!(await marcarLeidas(ids))) avisar(`No se pudo guardar que va por ${nombres}. Revise la conexión e intente de nuevo.`, "mal");
}

/* --- Tarjetas ---------------------------------------------------------------------- */

// En el salón los llamados ya salen arriba de las zonas: la tarjeta flotante
// encima sería el mismo aviso dos veces. La alerta grande sí sale.
const enSalon = computed(() => route.name === "mesero-salon");

const tarjetas = computed(() => {
  if (enSalon.value) return [];
  const visibles = llamados.value.filter((l) => !ocultos.has(l.id));
  return [
    ...visibles.filter((l) => esperando(l) && (!esMiLlamado(l) || minimizados.has(l.id))),
    ...visibles.filter(loLlevo),
  ];
});
// Tres a la vista como mucho, y en teléfono una: dos ya tapaban media pantalla
// a quien está cobrando. El resto se resume.
const pantallaAncha = matchMedia("(min-width: 40rem)");
const ancha = ref(pantallaAncha.matches);
const alCambiarAncho = (e) => {
  ancha.value = e.matches;
  nextTick(medir);
};
pantallaAncha.addEventListener("change", alCambiarAncho);
const mostradas = computed(() => tarjetas.value.slice(0, ancha.value ? 3 : 1));
/**
 * Lo que ocupan las tarjetas, para que la pantalla les abra sitio (el marco le
 * suma esto a su contenido y las hojas se acortan). Se quedan ahí hasta que
 * alguien responda: tapando la primera cuenta o la × de una hoja, un toque que
 * iba para eso terminaba en «Voy en camino».
 */
const pila = useTemplateRef("pila");
function medir() {
  let alto = 0;
  // La que se está yendo sigue un instante en la página: ya no cuenta.
  for (const el of pila.value?.querySelectorAll("[data-ocupa]:not(.llamado-leave-active, .llamado-leave-active *)") ?? []) alto += el.offsetHeight + 8;
  abrirSitio(alto);
}

/**
 * Con la página ya bajada, abrir sitio arriba correría todo bajo el dedo de
 * quien está tocando un plato: se baja lo mismo de una vez y nada se mueve.
 * Se compensa lo que de verdad cambió: Ajustes no abre sitio, y al final de la
 * página el navegador ya recorta por su cuenta.
 */
function abrirSitio(alto) {
  const raiz = document.documentElement;
  const contenido = document.getElementById("contenido");
  const y = window.scrollY;
  const quieta = contenido && y > 0 && !document.querySelector("dialog[open]");
  const relleno = () => parseFloat(getComputedStyle(contenido).paddingTop);
  if (quieta) raiz.dataset.sinMover = "";
  const antes = quieta ? relleno() : 0;
  raiz.style.setProperty("--avisos-llamado", `${alto}px`);
  if (!quieta) return;
  const cambio = relleno() - antes;
  if (cambio) window.scrollTo({ top: y + cambio, behavior: "instant" });
  requestAnimationFrame(() => delete raiz.dataset.sinMover);
}
const restantes = computed(() => tarjetas.value.length - mostradas.value.length);

// Lo minimizado no se olvida: recuerda, más suave, hasta que se responda o
// el servidor se lo pase a otro.
const porRecordar = computed(() =>
  llamados.value.some((l) => esperando(l) && minimizados.has(l.id) && !ocultos.has(l.id)),
);
watch(() => mostradas.value.map((l) => `${l.id}${l.estado}`).join() + restantes.value + listos.value.map((g) => g.clave).join(), () => nextTick(medir), { immediate: true });

let recordatorio = null;
watch(porRecordar, (si) => {
  clearInterval(recordatorio);
  recordatorio = si
    ? setInterval(() => {
        if (!urgente.value && !document.hidden) tonoSuave();
      }, CADA_RECORDATORIO_MS)
    : null;
}, { immediate: true });

/* --- Avisos cortos ------------------------------------------------------------------ */

// El más reciente. Los demás no se apilan: siguen en la campana.
const avisoVisible = computed(() => avisos.at(-1) ?? null);

function avisar(texto, tipo = "bien") {
  const id = siguienteAviso++;
  // El mismo aviso dos veces solo se renueva.
  avisos.splice(0, avisos.length, { id, texto, tipo });
  setTimeout(() => quitarAviso(id), tipo === "mal" ? 8000 : 5000);
}

function quitarAviso(id) {
  const i = avisos.findIndex((a) => a.id === id);
  if (i !== -1) avisos.splice(i, 1);
}

function alAvisar(evento) {
  avisar(evento.detail.texto, evento.detail.tipo);
}

/* --- Ciclo de vida ------------------------------------------------------------- */

let reloj = null;

function iniciar() {
  if (temporizador || sinPermiso() || !auth.autenticado) return;
  cargar();
  temporizador = setInterval(cargar, 3000);
}

function detener() {
  clearInterval(temporizador);
  temporizador = null;
}

function alVolver() {
  if (!document.hidden) cargar();
}

// Cerrar sesión apaga el sondeo; volver a entrar lo enciende. Igual si el
// administrador le da o le quita el permiso con la pantalla abierta.
watch(() => auth.autenticado && permitido.value, (si) => {
  if (si) {
    iniciar();
  } else {
    detener();
    olvidarLlamados();
  }
});

// `pointerup` y `click`, no `pointerdown`: en un teléfono, apoyar el dedo
// todavía no cuenta como permiso para sonar.
const TOQUES = ["pointerup", "click", "keydown"];

onMounted(() => {
  iniciar();
  reloj = setInterval(() => {
    if (llamados.value.length || listos.value.length) ahora.value = Date.now();
  }, 1000);
  document.addEventListener("visibilitychange", alVolver);
  for (const t of TOQUES) document.addEventListener(t, desbloquearAudio, { passive: true });
  window.addEventListener("menuflow:aviso", alAvisar);
  // Venía de otra pantalla con la alerta puesta (p. ej. tocó «atrás»).
  if (urgente.value) atenderUrgente(urgente.value, null);
});

onBeforeUnmount(() => {
  detener();
  pararTimbre();
  retirar();
  clearInterval(reloj);
  clearInterval(recordatorio);
  clearTimeout(relojLista);
  pantallaAncha.removeEventListener("change", alCambiarAncho);
  document.documentElement.style.removeProperty("--avisos-llamado");
  document.removeEventListener("visibilitychange", alVolver);
  for (const t of TOQUES) document.removeEventListener(t, desbloquearAudio);
  window.removeEventListener("menuflow:aviso", alAvisar);
  // El contexto de audio NO se cierra: la siguiente pantalla lo reusa ya
  // desbloqueado, sin esperar otro toque.
});
</script>

<template>
  <!-- ===== Alerta: te solicitan en una mesa ===== -->
  <dialog
    ref="dialogo"
    aria-labelledby="alerta-mesa-titulo" aria-describedby="alerta-mesa-detalle"
    class="alerta m-0 h-dvh max-h-none w-full max-w-none flex-col overflow-x-hidden overflow-y-auto border-0 bg-alerta p-0 text-white open:flex"
    :class="{ sale: saliendo }"
    @cancel.prevent="minimizar" @close="alCerrarse"
  >
    <div
      v-if="mostrado"
      class="mx-auto flex w-full max-w-[560px] flex-1 flex-col px-5 pt-[calc(1rem+env(safe-area-inset-top))] pb-[calc(1.25rem+env(safe-area-inset-bottom))] sm:px-8"
    >
      <!-- Sin un toque previo el navegador no deja sonar: se dice y se pide. -->
      <p v-if="!audioListo" class="self-center rounded-full bg-black/25 px-4 py-2 text-center text-[14px] font-bold">
        Toque la pantalla para que suene
      </p>

      <div class="flex flex-1 flex-col items-center justify-center py-6 text-center">
        <span class="campana relative grid size-24 flex-none place-items-center rounded-full bg-white text-alerta sm:size-28" aria-hidden="true">
          <span class="onda"></span>
          <span class="onda onda--2"></span>
          <svg v-if="mostrado.motivo === 'cuenta'" class="icono" width="46" height="46" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6" /></svg>
          <svg v-else class="icono" width="46" height="46" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
        </span>

        <h2 id="alerta-mesa-titulo" ref="titulo" tabindex="-1" class="mt-9 outline-none">
          <span class="block text-[22px] leading-tight font-bold sm:text-[26px]">{{ teSolicitan(mostrado) }}</span>
          <span class="mt-1 block text-[clamp(3.25rem,17vw,6rem)] leading-[0.98] font-extrabold tracking-[-0.03em] break-words">{{ nombreMesa(mostrado) }}</span>
        </h2>

        <div id="alerta-mesa-detalle" class="mt-4 flex flex-col items-center gap-3">
          <p class="text-[19px] leading-snug font-bold sm:text-[21px]">
            {{ mostrado.zona_nombre }} · {{ haceCuanto(mostrado.creado) }}
          </p>
          <p v-if="mostrado.motivo === 'cuenta'" class="rounded-full bg-white px-5 py-2 text-[18px] font-extrabold text-alerta">
            Pide la cuenta
          </p>
          <p v-if="otrasUrgentes.length" class="text-[15px] leading-snug font-semibold">
            También {{ otrasUrgentes.length === 1 ? "espera" : "esperan" }}: {{ otrasUrgentes.join(", ") }}
          </p>
        </div>
      </div>

      <p v-if="fallo.id === mostrado.id" role="alert" class="mb-3 rounded-2xl bg-white px-4 py-3 text-center text-[15px] font-bold text-alerta">
        {{ fallo.texto }}
      </p>

      <div class="grid flex-none gap-2.5">
        <button
          @click="responderAlerta(irEnCamino)"
          class="pulsa min-h-[72px] cursor-pointer rounded-[20px] bg-white px-4 text-[24px] font-extrabold tracking-[-0.01em] text-alerta shadow-[0_8px_24px_rgba(0,0,0,.25)]"
        >Voy en camino</button>
        <div class="grid grid-cols-2 gap-2.5">
          <button
            @click="responderAlerta(cerrarLlamado)"
            class="pulsa min-h-[60px] cursor-pointer rounded-2xl bg-black/20 px-2 text-[17px] font-bold ring-2 ring-white/80 ring-inset"
          >Ya los atendí</button>
          <button
            @click="minimizar"
            class="pulsa min-h-[60px] cursor-pointer rounded-2xl bg-black/20 px-1 text-[16px] font-bold"
          >Recordarme luego</button>
        </div>
      </div>
    </div>
  </dialog>

  <!-- ===== Tarjetas =====
       Debajo de la barra del marco, centrados; en teléfono casi a lo ancho.
       `pointer-events-none` en el contenedor: el hueco entre tarjetas no roba
       toques a la pantalla de atrás. -->
  <p class="sr-only" role="alert">{{ anuncio }}</p>
  <p class="sr-only" role="status">{{ anuncioListos }}</p>
  <div
    class="pointer-events-none fixed inset-x-3 top-[calc(var(--marco-cabecera)+0.5rem)] z-[60] mx-auto flex max-w-[440px] flex-col gap-2 sm:max-w-[580px] lg:right-6 lg:mr-0"
    ref="pila" role="region" aria-label="Mesas que llaman y pedidos listos"
  >
    <TransitionGroup name="llamado">
      <div
        v-for="l in mostradas" :key="`l${l.id}`" data-ocupa
        class="vidrio pointer-events-auto flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[18px] p-2.5 pl-3"
        :class="loLlevo(l)
          ? 'shadow-[0_0_0_1.5px_var(--color-panel-marca),0_8px_24px_rgba(0,0,0,.14)]'
          : 'shadow-[0_0_0_2px_var(--color-alerta),0_12px_32px_rgba(0,0,0,.18)]'"
      >
        <span
          class="grid size-10 flex-none place-items-center rounded-xl text-white"
          :class="loLlevo(l) ? 'bg-panel-marca' : 'bg-alerta'" aria-hidden="true"
        >
          <svg v-if="loLlevo(l)" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12h15M13 6l6 6-6 6" /></svg>
          <svg v-else-if="l.motivo === 'cuenta'" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6" /></svg>
          <svg v-else width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
        </span>

        <p class="min-w-0 flex-1 basis-32 text-[15px] leading-snug text-panel-tinta">
          <strong class="font-extrabold">{{ nombreMesa(l) }} · {{ l.zona_nombre }}</strong>
          {{ loLlevo(l) ? "" : queQuiere(l) }}
          <span class="block text-[13px] font-semibold text-ajustes-texto-2">{{ detalleTarjeta(l) }}</span>
        </p>

        <div class="ml-auto flex flex-none items-center gap-1.5">
          <button
            v-if="loLlevo(l)"
            @click="responder(l, cerrarLlamado)"
            class="pulsa min-h-11 cursor-pointer rounded-xl bg-panel-marca px-4 text-[14px] font-extrabold text-white"
          >Ya los atendí</button>
          <button
            v-else
            @click="responder(l, irEnCamino)"
            class="pulsa min-h-11 cursor-pointer rounded-xl bg-alerta px-4 text-[14px] font-extrabold text-white"
          >Voy en camino</button>
          <button
            @click="ocultos.add(l.id)"
            :aria-label="`Ocultar el aviso de ${l.mesa_nombre}. Sigue en el Salón.`"
            class="pulsa grid size-11 cursor-pointer place-items-center rounded-full bg-black/6 text-panel-tinta/75"
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </div>
      </div>

      <button
        v-if="restantes > 0" key="mas" data-ocupa
        @click="router.push({ name: 'mesero-salon' })"
        class="vidrio pulsa pointer-events-auto min-h-11 cursor-pointer self-center rounded-full px-4 text-[13px] font-bold text-alerta shadow-[0_0_0_1px_rgba(176,0,32,.35)]"
      >Y {{ restantes }} {{ restantes === 1 ? "mesa más" : "mesas más" }} · ver el salón</button>

      <TarjetaListos
        v-if="listos.length" key="listos"
        :grupos="listos" :hace-cuanto="haceCuanto"
        :encima="`${mostradas.map((l) => l.id)}|${restantes > 0}|${conexion}`"
        @voy="irPorListos"
      />
    </TransitionGroup>
  </div>

  <!-- ===== Aviso corto =====
       Va sobre la barra de arriba y no sobre el contenido: ahí tapaba la
       primera cuenta justo cuando el mesero iba a tocarla. Uno a la vez. -->
  <div
    class="pointer-events-none fixed inset-x-2 top-[calc(env(safe-area-inset-top)+2px)] z-[70] mx-auto max-w-[440px] lg:right-6 lg:mr-0"
    aria-live="polite"
  >
    <Transition name="llamado">
      <div
        v-if="avisoVisible" :key="avisoVisible.id"
        :role="avisoVisible.tipo === 'mal' ? 'alert' : undefined"
        class="pointer-events-auto flex items-center gap-3 rounded-[18px] py-1 pr-1.5 pl-4 text-white shadow-[0_10px_30px_rgba(0,0,0,.22)]"
        :class="avisoVisible.tipo === 'mal' ? 'bg-alerta' : 'bg-panel-tinta'"
      >
        <span class="text-[17px] font-extrabold" aria-hidden="true">{{ avisoVisible.tipo === "mal" ? "!" : "✓" }}</span>
        <span class="min-w-0 flex-1 text-[15px] leading-snug font-bold">{{ avisoVisible.texto }}</span>
        <button
          @click="quitarAviso(avisoVisible.id)" aria-label="Cerrar el aviso"
          class="pulsa grid size-11 flex-none cursor-pointer place-items-center rounded-full"
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
        </button>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
/* Material translúcido (SPEC-027 §7): la pantalla se adivina por debajo. */
.vidrio {
  background: rgba(255, 255, 255, 0.86);
  backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%);
}

.pulsa {
  transition: transform 100ms ease-out, background-color 150ms, opacity 150ms;
}
.pulsa:active {
  transform: scale(0.97);
}

/* --- Alerta ------------------------------------------------------------------- */

.alerta[open] {
  animation: alerta-entra 260ms ease-out;
}
.alerta::backdrop {
  background: var(--color-alerta);
}
.alerta.sale {
  opacity: 0;
  transform: translateY(24px);
  transition: opacity 170ms ease-in, transform 170ms ease-in;
}
@keyframes alerta-entra {
  from { opacity: 0; transform: translateY(24px); }
}

/* Sobre el rojo, el foco del teclado va en blanco: el verde no se vería. */
.alerta button:focus-visible {
  outline: 3px solid #fff;
  outline-offset: 3px;
}

/* Ondas que salen de la campana: se ven de reojo con el teléfono en la mesa.
   Una por segundo y pico, lejos de lo que puede molestar a alguien fotosensible. */
.onda {
  position: absolute;
  inset: 0;
  border-radius: 9999px;
  border: 3px solid #fff;
  opacity: 0;
  animation: onda 1.8s ease-out infinite;
}
.onda--2 {
  animation-delay: 0.9s;
}
@keyframes onda {
  0% { opacity: 0.75; transform: scale(1); }
  100% { opacity: 0; transform: scale(2.1); }
}
.icono {
  animation: timbra 1.4s ease-in-out infinite;
  transform-origin: 50% 10%;
}
@keyframes timbra {
  0%, 55%, 100% { transform: rotate(0); }
  8%, 24%, 40% { transform: rotate(14deg); }
  16%, 32%, 48% { transform: rotate(-14deg); }
}

/* --- Tarjetas: entran desde arriba con resorte y se van por el mismo camino --- */

.llamado-enter-active {
  transition:
    transform 420ms var(--ease-resorte, linear(0, 0.009, 0.035 2.1%, 0.141 4.4%, 0.723 12.9%, 0.938 16.7%, 1.017 20.5%, 1.043 24.6%, 1.035 29.3%, 1.007 41.5%, 0.998 51.8%, 1)),
    opacity 200ms ease-out;
}
.llamado-leave-active {
  transition: transform 220ms ease-in, opacity 180ms ease-in;
}
.llamado-enter-from,
.llamado-leave-to {
  transform: translateY(-16px);
  opacity: 0;
}

@media (prefers-reduced-motion: reduce) {
  .llamado-enter-from,
  .llamado-leave-to,
  .alerta.sale {
    transform: none;
  }
  .pulsa:active {
    transform: none;
  }
  .alerta[open],
  .icono,
  .onda {
    animation: none;
  }
  /* Quieto pero igual de visible: un aro fijo alrededor de la campana. */
  .onda {
    opacity: 0.6;
    transform: scale(1.22);
  }
  .onda--2 {
    opacity: 0.3;
    transform: scale(1.45);
  }
}

@media (prefers-reduced-transparency: reduce) {
  .vidrio {
    background: #fff;
    backdrop-filter: none;
    -webkit-backdrop-filter: none;
  }
}
</style>
