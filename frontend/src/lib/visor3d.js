/**
 * El visor 3D del plato (SPEC-026, etapa 6; ADR-010): lo que comparten el cliente y la vista
 * previa del panel alrededor de <model-viewer>.
 *
 * El visor pesa unos 289 KB gzip con three dentro, así que se descarga solo cuando se pide
 * (regla 3, R1): al tocar el ícono de AR, o al entrar por el QR de un plato. Este módulo es
 * chico y va con el menú; la librería llega en su propio chunk.
 */
import { readonly, ref } from "vue";

const base = import.meta.env.BASE_URL;
let carga = null;

/**
 * Descarga y registra <model-viewer>, una sola vez: su `customElements.define` no se protege
 * de una segunda llamada.
 *
 * SPEC-026 (D26, regla 11): los decodificadores apuntan a esta misma instancia y no existen.
 * El GLB que entrega el servidor nunca los necesita (ADR-011). Si un modelo comprimido se
 * colara, falla aquí en vez de ir a un CDN. Van antes de importar, porque cada <model-viewer>
 * los lee al crearse. Meshopt queda sin activar: sin `meshoptDecoderLocation`, un GLB con
 * meshopt no carga, y el servidor nunca lo entrega.
 */
export function cargarVisor3D() {
  self.ModelViewerElement ??= {};
  self.ModelViewerElement.dracoDecoderLocation ??= `${base}decodificadores/draco/`;
  self.ModelViewerElement.ktx2TranscoderLocation ??= `${base}decodificadores/basis/`;
  self.ModelViewerElement.lottieLoaderLocation ??= `${base}decodificadores/lottie.js`;
  // Si la descarga falla (sin red), se olvida la promesa: «Reintentar» la vuelve a pedir.
  carga ??= import("@google/model-viewer").catch((error) => {
    carga = null;
    throw error;
  });
  return carga;
}

/**
 * Android solo por WebXR, sin Scene Viewer (D9, pregunta 12); iPhone por AR Quick Look. Si un
 * día se agrega Scene Viewer de respaldo, va al final, y hay que probar que su
 * `#model-viewer-no-ar-fallback` y su `history.back()` no cierren la hoja.
 */
export const MODOS_AR = "webxr quick-look";

/**
 * Lo que anuncia el lector de pantalla al girar el plato (pregunta 10: en español, en el
 * código). Ya serializado, porque va en el atributo `a11y`. Son las doce posiciones que lee
 * model-viewer 4.4.0 (cuatro alrededor por tres de altura) y la invitación a moverlo: la que
 * falte se anunciaría en inglés («View from stage …»).
 */
export const A11Y_ES = JSON.stringify({
  front: "Vista de frente",
  right: "Vista desde la derecha",
  back: "Vista desde atrás",
  left: "Vista desde la izquierda",
  "upper-front": "Vista desde arriba, de frente",
  "upper-right": "Vista desde arriba, por la derecha",
  "upper-back": "Vista desde arriba, por detrás",
  "upper-left": "Vista desde arriba, por la izquierda",
  "lower-front": "Vista desde abajo, de frente",
  "lower-right": "Vista desde abajo, por la derecha",
  "lower-back": "Vista desde abajo, por detrás",
  "lower-left": "Vista desde abajo, por la izquierda",
  "interaction-prompt": "Gíralo con el dedo, con el ratón o con las flechas del teclado.",
});

/** El nombre de la región de anuncios del visor, que model-viewer trae fijo en inglés. */
export const ETIQUETA_ANUNCIOS = "Anuncios del visor";

/**
 * Verdadero en un iPhone o iPad con iOS anterior a 15.5 (D10). Con el USDZ que genera el
 * visor (una URL `blob:`), Quick Look ignora el tamaño fijo hasta la 15.0 (WebKit 226265) y no
 * abre el modelo de la 15.1 a la 15.4 (WebKit 236069). Esos equipos cuentan como sin AR,
 * salvo que el plato tenga USDZ propio.
 *
 * Desde iPadOS 13 el iPad se presenta como un Mac: entonces la versión es la de Safari
 * («Version/15.4»), que sigue a la del sistema. Si no se puede saber, no se lo trata como viejo.
 */
export function iosSinTamanoFijo(agente = navigator.userAgent, toques = navigator.maxTouchPoints ?? 0) {
  let version = /\b(?:iPhone|iPad|iPod)\b.*?\bOS (\d+)[_.](\d+)/.exec(agente);
  if (!version && /\bMacintosh\b/.test(agente) && toques > 1) version = /\bVersion\/(\d+)\.(\d+)/.exec(agente);
  if (!version) return false;
  const [mayor, menor] = [Number(version[1]), Number(version[2])];
  return mayor < 15 || (mayor === 15 && menor < 5);
}

/**
 * La AR de Android falló en esta visita (D28). Copia lo que hace model-viewer, que después de
 * un fallo de WebXR la bloquea hasta recargar la página (una variable de módulo): desde
 * entonces, cualquier plato muestra el aviso de la cámara, no el de «equipo sin AR».
 */
const arFallida = ref(false);
export const arFallidaEnEstaVisita = readonly(arFallida);

export function marcarArFallida() {
  arFallida.value = true;
}
