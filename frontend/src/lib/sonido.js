import { ref } from "vue";

/**
 * Tonos y vibración de los avisos al personal (SPEC-027 §4, SPEC-028 B3).
 *
 * Los tonos salen de Web Audio: sin archivos que descargar ni guardar. El
 * contexto es UNO para toda la página, así la pantalla siguiente lo encuentra
 * ya desbloqueado.
 *
 * Los navegadores no dejan sonar nada hasta que la persona toca la página
 * alguna vez. `audioListo` dice si ya se puede: la alerta lo usa para pedir
 * ese toque en vez de quedarse muda sin explicación.
 */
export const audioListo = ref(false);

let ctx = null;
// Lo último que quiso sonar con el audio dormido. Uno solo: si se guardaran
// todos, al despertar sonarían juntos en un estallido.
let pendiente = null;

function alCambiarEstado() {
  audioListo.value = ctx?.state === "running";
  if (!audioListo.value || !pendiente) return;
  const { notas, volumen, cuando } = pendiente;
  pendiente = null;
  if (Date.now() - cuando < 3000) tocar(notas, volumen);
}

/** Se llama en cada toque o tecla; con el audio ya despierto no hace nada. */
export function desbloquearAudio() {
  try {
    const Contexto = window.AudioContext || window.webkitAudioContext;
    if (!Contexto) return;
    if (!ctx) {
      ctx = new Contexto();
      ctx.onstatechange = alCambiarEstado;
    }
    // En iPhone una llamada lo deja «interrupted», no «suspended».
    if (ctx.state !== "running") ctx.resume().then(alCambiarEstado, () => {});
    else alCambiarEstado();
  } catch {
    // Sin audio quedan la pantalla y la vibración.
  }
}

/** ¿La persona ya tocó la página? Si el navegador no lo dice, se intenta. */
const huboToque = () => navigator.userActivation?.hasBeenActive !== false;

function tocar(notas, volumen) {
  if (ctx?.state !== "running") {
    pendiente = { notas, volumen, cuando: Date.now() };
    audioListo.value = false;
    if (huboToque()) desbloquearAudio();
    return;
  }
  const t0 = ctx.currentTime + 0.02;
  for (const [frecuencia, desfase, duracion] of notas) {
    const osc = ctx.createOscillator();
    const vol = ctx.createGain();
    // Triangular: con más armónicos que el seno, se oye en un salón con ruido.
    osc.type = "triangle";
    osc.frequency.value = frecuencia;
    // Sube y baja en rampa: sin ella el corte seco suena a chasquido.
    const t = t0 + desfase;
    vol.gain.setValueAtTime(0.0001, t);
    vol.gain.exponentialRampToValueAtTime(volumen, t + 0.02);
    vol.gain.exponentialRampToValueAtTime(0.0001, t + duracion);
    osc.connect(vol).connect(ctx.destination);
    osc.start(t);
    osc.stop(t + duracion + 0.02);
  }
}

/** Dos notas subiendo: un aviso que no corre prisa. */
export function tonoSuave() {
  tocar([[880, 0, 0.14], [1320, 0.16, 0.14]], 0.3);
  vibrar([120, 60, 120]);
}

/** Timbre de puerta, «din-don» que baja: hay comida esperando. */
export function tonoListo() {
  tocar([[1319, 0, 0.3], [1047, 0.26, 0.55]], 0.6);
  vibrar([250, 100, 250]);
}

/** Timbre insistente: «ta-tín ta-tín». Lo repite quien lo llama. */
export function tonoUrgente() {
  tocar([[988, 0, 0.16], [1480, 0.17, 0.24], [988, 0.52, 0.16], [1480, 0.69, 0.3]], 0.7);
  vibrar([400, 120, 400, 120, 500]);
}

/**
 * Campana de cocina: tres notas subiendo, dos veces, y más fuerte que las
 * demás. Compite con la campana extractora, y no se confunde con el timbre
 * del mesero, que va y viene entre dos notas.
 */
export function tonoCocina() {
  const campana = (t) => [[1047, t, 0.2], [1319, t + 0.18, 0.2], [1568, t + 0.36, 0.5]];
  tocar([...campana(0), ...campana(1)], 0.9);
  vibrar([300, 120, 300]);
}

export function vibrar(patron) {
  try {
    // Sin un toque previo el navegador la bloquea y deja un error en consola.
    if (huboToque()) navigator.vibrate?.(patron);
  } catch {
    // Safari no tiene vibración; no pasa nada.
  }
}

/** Al responder se calla ya, no cuando termine el timbre que iba sonando. */
export function callar() {
  pendiente = null;
  vibrar(0);
}
