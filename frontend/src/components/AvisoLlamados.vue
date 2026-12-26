<script>
import { reactive } from "vue";

/*
 * Estado del MÓDULO, no del componente: cada pantalla del personal trae su
 * propio MarcoInterno, así que este aviso se desmonta y se vuelve a montar
 * en cada navegación. Si lo que ya sonó viviera en el componente, el mismo
 * llamado volvería a sonar cada vez que el mesero cambia de pantalla.
 */
const sonados = new Set();
const descartados = reactive(new Set());
// Token con el que la API respondió 403: con ESA sesión no se vuelve a
// preguntar. Otra persona que entra en el mismo aparato sí se averigua.
let tokenSinPermiso = null;
let audio = null;
</script>

<script setup>
/**
 * Aviso en vivo de los llamados de las mesas (SPEC-027 §4), para el personal.
 *
 * Vive en el marco interno, así que acompaña al mesero en TODAS sus
 * pantallas: está tomando un pedido o cobrando y aun así se entera de que la
 * mesa 12 lo llama. Consulta `/api/llamados/` cada 3 s — como la burbuja de
 * notificaciones (SPEC-006) —, y el aviso al teléfono bloqueado va aparte,
 * por Web Push.
 *
 * Al llegar un llamado nuevo: tarjeta flotante translúcida, tono corto y
 * vibración. El tono sale de Web Audio (sin archivos que descargar ni
 * cachear) y suena UNA vez por llamado: el sondeo lo vuelve a ver cada 3 s y
 * sonar cada vez volvería loco a cualquiera.
 *
 * Quien no tiene el permiso `servicio.llamados` (cocina, un vigilante de
 * mesas…) recibe 403 la primera vez y el componente deja de preguntar.
 */
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { listarLlamados, atenderLlamado } from "../api/pedidos";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();

const llamados = ref([]);
// Los que ya sonaron (`sonados`) y los que el mesero cerró con la ×
// (`descartados`) viven arriba, en el módulo. Duran lo que dure la página:
// recargar vuelve a avisar de lo pendiente, y eso está bien.
const atendiendo = ref(null);
let temporizador = null;

const sinPermiso = () => tokenSinPermiso !== null && tokenSinPermiso === auth.token;

// En el salón los llamados ya salen como avisos rojos arriba de las zonas:
// la tarjeta flotante encima sería el mismo aviso dos veces. Ahí solo suena.
const enSalon = computed(() => route.name === "mesero-salon");

const visibles = computed(() =>
  enSalon.value ? [] : llamados.value.filter((l) => !descartados.has(l.id)),
);
// Tres a la vista como mucho; el resto se resume para no tapar la pantalla.
const mostrados = computed(() => visibles.value.slice(0, 3));
const restantes = computed(() => visibles.value.length - mostrados.value.length);

async function cargar() {
  if (sinPermiso() || !auth.autenticado || document.hidden) return;
  try {
    const lista = await listarLlamados();
    const nuevos = lista.filter((l) => !sonados.has(l.id));
    llamados.value = lista;
    if (nuevos.length) {
      nuevos.forEach((l) => sonados.add(l.id));
      sonar();
      // El salón, si está abierto, se recarga ya en vez de esperar su turno.
      window.dispatchEvent(new CustomEvent("menuflow:llamado-nuevo"));
    }
  } catch (e) {
    if (e.response?.status === 403) {
      tokenSinPermiso = auth.token;
      detener();
    }
    // Cualquier otro fallo (red, 401 que ya cierra sesión) se reintenta solo.
  }
}

/**
 * «Voy para allá». Optimista: la tarjeta se va ya. Un 409 quiere decir que
 * otro mesero ya fue — también se va, la mesa está atendida.
 */
async function atender(llamado) {
  atendiendo.value = llamado.id;
  llamados.value = llamados.value.filter((l) => l.id !== llamado.id);
  // Una consulta que ya iba en camino lo traería de vuelta por un instante.
  descartados.add(llamado.id);
  try {
    await atenderLlamado(llamado.id);
    avisarAtendido(llamado.id);
  } catch (e) {
    if (e.response?.status === 409) avisarAtendido(llamado.id);
    else {
      descartados.delete(llamado.id);
      llamados.value = [llamado, ...llamados.value];
    }
  } finally {
    atendiendo.value = null;
  }
}

function descartar(llamado) {
  descartados.add(llamado.id);
}

function avisarAtendido(id) {
  window.dispatchEvent(new CustomEvent("menuflow:llamado-atendido", { detail: { id } }));
}

/** El salón atendió uno: la tarjeta se va sin esperar al siguiente sondeo. */
function alAtenderFuera(evento) {
  descartados.add(evento.detail?.id);
  llamados.value = llamados.value.filter((l) => l.id !== evento.detail?.id);
}

/* --- Tono y vibración -------------------------------------------------------- */

/**
 * Los navegadores no dejan sonar nada hasta que la persona toca la página
 * alguna vez. Por eso el contexto de audio se crea (o se despierta) con el
 * primer toque, y el tono de un llamado posterior ya puede sonar.
 */
function contextoAudio() {
  const Contexto = window.AudioContext || window.webkitAudioContext;
  if (!Contexto) return null;
  if (!audio) audio = new Contexto();
  if (audio.state === "suspended") audio.resume().catch(() => {});
  return audio;
}

function desbloquearAudio() {
  contextoAudio();
}

/** Dos notas cortas, subiendo: se oye en un salón con ruido sin asustar. */
function sonar() {
  try {
    const ctx = contextoAudio();
    if (ctx) {
      const t0 = ctx.currentTime + 0.02;
      [[880, 0], [1320, 0.16]].forEach(([frecuencia, desfase]) => {
        const osc = ctx.createOscillator();
        const vol = ctx.createGain();
        osc.type = "sine";
        osc.frequency.value = frecuencia;
        // Sube y baja en rampa: sin ella el corte seco suena a chasquido.
        vol.gain.setValueAtTime(0.0001, t0 + desfase);
        vol.gain.exponentialRampToValueAtTime(0.35, t0 + desfase + 0.02);
        vol.gain.exponentialRampToValueAtTime(0.0001, t0 + desfase + 0.14);
        osc.connect(vol).connect(ctx.destination);
        osc.start(t0 + desfase);
        osc.stop(t0 + desfase + 0.16);
      });
    }
  } catch {
    // Sin audio queda la tarjeta y la vibración: el aviso no depende del tono.
  }
  try {
    // Sin un toque previo el navegador la bloquea y deja un error en consola.
    if (navigator.userActivation?.hasBeenActive !== false) navigator.vibrate?.([120, 60, 120]);
  } catch {
    // Safari no tiene vibración; no pasa nada.
  }
}

/* --- Ciclo de vida ------------------------------------------------------------- */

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

// Cerrar sesión apaga el sondeo; volver a entrar lo enciende.
watch(() => auth.autenticado, (si) => {
  if (si) {
    iniciar();
  } else {
    detener();
    llamados.value = [];
  }
});

onMounted(() => {
  iniciar();
  document.addEventListener("visibilitychange", alVolver);
  document.addEventListener("pointerdown", desbloquearAudio, { passive: true });
  window.addEventListener("menuflow:llamado-atendido", alAtenderFuera);
});

onUnmounted(() => {
  detener();
  document.removeEventListener("visibilitychange", alVolver);
  document.removeEventListener("pointerdown", desbloquearAudio);
  window.removeEventListener("menuflow:llamado-atendido", alAtenderFuera);
  // El contexto de audio NO se cierra: la siguiente pantalla lo reusa ya
  // desbloqueado, sin esperar otro toque.
});
</script>

<template>
  <!-- Debajo de la barra del marco, centrado; en teléfono casi a lo ancho.
       `pointer-events-none` en el contenedor: el hueco entre tarjetas no
       roba toques a la pantalla de atrás. -->
  <div
    class="pointer-events-none fixed inset-x-3 top-[76px] z-[60] mx-auto flex max-w-[440px] flex-col gap-2"
    role="region" aria-label="Mesas que llaman" aria-live="assertive"
  >
    <TransitionGroup name="llamado">
      <div
        v-for="l in mostrados" :key="l.id"
        class="vidrio pointer-events-auto flex flex-wrap items-center gap-3 rounded-[18px] p-3 pl-3.5 shadow-[0_0_0_2px_#B00020,0_12px_32px_rgba(0,0,0,.18)]"
      >
        <span class="grid size-10 flex-none place-items-center rounded-xl bg-alerta text-white" aria-hidden="true">
          <svg v-if="l.motivo === 'cuenta'" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6" /></svg>
          <svg v-else width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
        </span>

        <p class="min-w-0 flex-1 basis-36 text-[15px] leading-snug text-panel-tinta">
          <strong class="font-extrabold">{{ l.mesa_nombre }} · {{ l.zona_nombre }}</strong>
          {{ l.motivo === "cuenta" ? "pide la cuenta" : (l.para_mi ? "te llama" : "llama") }}
          <span class="block text-[12.5px] font-semibold text-panel-tinta/55">
            {{ l.para_mi ? "Es tu mesa" : "Para cualquier mesero" }}
          </span>
        </p>

        <div class="flex flex-none items-center gap-1.5">
          <button
            @click="atender(l)" :disabled="atendiendo === l.id"
            class="pulsa min-h-11 cursor-pointer rounded-xl bg-alerta px-4 text-[14px] font-extrabold text-white disabled:opacity-60"
          >Voy para allá</button>
          <button
            @click="descartar(l)"
            :aria-label="`Ocultar el aviso de ${l.mesa_nombre}`"
            class="pulsa grid size-11 cursor-pointer place-items-center rounded-full bg-black/6 text-panel-tinta/70"
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </div>
      </div>

      <button
        v-if="restantes > 0" key="mas"
        @click="router.push({ name: 'mesero-salon' })"
        class="vidrio pulsa pointer-events-auto min-h-11 cursor-pointer self-center rounded-full px-4 text-[13px] font-bold text-alerta shadow-[0_0_0_1px_rgba(176,0,32,.35)]"
      >Y {{ restantes }} {{ restantes === 1 ? "mesa más" : "mesas más" }} · ver el salón</button>
    </TransitionGroup>
  </div>
</template>

<style scoped>
/* Material translúcido (SPEC-027 §7): la pantalla se adivina por debajo. */
.vidrio {
  background: rgba(255, 255, 255, 0.8);
  backdrop-filter: blur(20px) saturate(180%);
  -webkit-backdrop-filter: blur(20px) saturate(180%);
}

.pulsa {
  transition: transform 100ms ease-out, background-color 150ms, opacity 150ms;
}
.pulsa:active {
  transform: scale(0.96);
}

/* Entra desde arriba con resorte amortiguado y se va por el mismo camino. */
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
  .llamado-leave-to {
    transform: none;
  }
  .pulsa:active {
    transform: none;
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
