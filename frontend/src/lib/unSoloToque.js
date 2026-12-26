/**
 * El segundo toque de un doble toque no puede ser para otro botón (personal).
 *
 * Al tocar «Voy en camino» ese botón se va y en el MISMO sitio aparece «Ya los
 * atendí»: con dos toques seguidos —lo normal con prisa, o si el primero
 * pareció no entrar— el llamado se cerraba y el cliente se quedaba esperando.
 * Lo mismo con «Habilitar» y «Quitar pedido automático».
 *
 * Regla: si en menos de medio segundo se toca otra vez el mismo punto y debajo
 * ya hay otra cosa (otro botón, o el mismo con otro nombre), ese toque se
 * descarta. Repetir sobre el mismo botón («+», «+», «+») sigue contando.
 *
 * La página del cliente lo resuelve en sus hojas (`lib/dobleToque`); aquí va
 * sobre el documento porque el cambio puede ocurrir en cualquier pantalla.
 */
const VENTANA_MS = 450;
const CERCA_PX = 24;

let ultimo = null; // { t, x, y, el, nombre }

const nombreDe = (el) => el?.getAttribute?.("aria-label") || el?.textContent?.trim() || "";

function filtrar(e) {
  // Con el teclado (detail 0) no hay dedo que se repita sin querer.
  if (!e.isTrusted || e.detail === 0) return;
  const el = e.target.closest?.("button, a, label, summary, [role='button']") ?? e.target;
  const antes = ultimo;
  const espera = antes ? e.timeStamp - antes.t : Infinity;
  // Tocar un <label> dispara además el clic de su casilla: es el mismo toque.
  if (espera < 15) return;
  ultimo = { t: e.timeStamp, x: e.clientX, y: e.clientY, el, nombre: nombreDe(el) };
  if (!antes || espera > VENTANA_MS) return;
  if (Math.hypot(e.clientX - antes.x, e.clientY - antes.y) > CERCA_PX) return;
  if (antes.el === el && antes.nombre === nombreDe(el)) return;
  e.preventDefault();
  e.stopImmediatePropagation();
}

/** Lo enciende el marco del personal mientras está en pantalla. */
export function cuidarDobleToque() {
  document.addEventListener("click", filtrar, true);
  return () => document.removeEventListener("click", filtrar, true);
}
