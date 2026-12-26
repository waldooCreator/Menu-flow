/**
 * Colores del restaurante que se puedan leer.
 *
 * La paleta la escoge el dueño en Ajustes y puede ser cualquiera: un amarillo
 * de marca sobre crema es bonito en el logo e ilegible en un precio. Aquí se
 * parte de SUS colores y se corrigen solo si no llegan al contraste AA (4,5:1);
 * una marca que ya se lee queda exactamente igual.
 *
 * Solo para la página del cliente, sobre su propia raíz: así ni las pantallas
 * internas ni la vista previa de Ajustes cambian.
 */

const MINIMO = 4.5;

/** Cualquier color de CSS → [r, g, b]. El lienzo del navegador lo normaliza. */
function leer(color) {
  const c = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  c.fillStyle = "#000";
  c.fillStyle = color;
  c.fillRect(0, 0, 1, 1);
  return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3);
}

/**
 * `#rgb` o `#rrggbb` → [r, g, b]; `null` si está a medio escribir. Sin lienzo:
 * lo usa Ajustes con cada tecla del campo de color.
 */
export function rgbDeHex(hex) {
  const h = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(String(hex ?? "").trim())?.[1];
  if (!h) return null;
  const seis = h.length === 3 ? [...h].map((x) => x + x).join("") : h;
  return [0, 2, 4].map((i) => parseInt(seis.slice(i, i + 2), 16));
}

/** Luminancia relativa (WCAG) de un [r, g, b]. */
export function luminancia(rgb) {
  const [r, g, b] = rgb.map((v) => {
    const x = v / 255;
    return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** Contraste WCAG entre dos [r, g, b]: de 1 (iguales) a 21 (negro y blanco). */
export function contraste(a, b) {
  const [claro, oscuro] = [luminancia(a), luminancia(b)].sort((x, y) => y - x);
  return (claro + 0.05) / (oscuro + 0.05);
}

const NEGRO = [0, 0, 0];
const BLANCO = [255, 255, 255];
const mezclar = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));
const css = (rgb) => `rgb(${rgb.join(" ")})`;

/** El primero de `opciones` que se lea sobre `fondo`; si ninguno, el que más. */
function queSeLea(fondo, opciones, minimo = MINIMO) {
  return opciones.find((o) => contraste(o, fondo) >= minimo)
    ?? opciones.reduce((mejor, o) => (contraste(o, fondo) > contraste(mejor, fondo) ? o : mejor));
}

/** Acerca `color` a `destino` lo justo para que se lea sobre `fondo`. */
function acercar(color, destino, fondo, minimo = MINIMO) {
  for (let t = 0; t < 1; t += 0.05) {
    const intento = mezclar(color, destino, t);
    if (contraste(intento, fondo) >= minimo) return intento;
  }
  return destino;
}

/** Variables CSS para la raíz de la página, después de `aplicarTemaCliente`. */
export function coloresLegibles() {
  const estilo = getComputedStyle(document.documentElement);
  const de = (nombre) => leer(estilo.getPropertyValue(nombre).trim());
  const lienzo = de("--c-bg");
  const tinta = de("--c-ink");
  const texto = queSeLea(lienzo, [tinta, NEGRO, BLANCO]);

  const suave = de("--c-brand-soft");
  const sobreSuave = [de("--c-brand"), tinta, lienzo, NEGRO, BLANCO];

  return {
    // Lo que dibuja el navegador (barras, el cursor) va con el fondo.
    "color-scheme": luminancia(lienzo) < 0.18 ? "dark" : "light",
    // La marca pinta textos sobre el lienzo y botones con letra color lienzo:
    // el contraste es el mismo en los dos sentidos, y se arregla de una.
    "--color-marca": css(acercar(de("--c-brand"), texto, lienzo)),
    "--color-tinta": css(texto),
    // Lo que se escribe encima de un aviso también se lee: pide algo más.
    "--color-alerta": css(acercar(de("--color-alerta"), texto, lienzo, 5.5)),
    // Texto secundario: la tinta aclarada, nunca la marca aclarada.
    "--texto-2": css(acercar(mezclar(texto, lienzo, 0.3), texto, lienzo, 5)),
    "--sobre-acento": css(queSeLea(de("--c-accent"), [tinta, lienzo, NEGRO, BLANCO])),
    "--sobre-suave": css(queSeLea(suave, sobreSuave)),
    // La inicial de un plato sin foto es enorme: le basta 3:1 (AA, texto grande).
    "--inicial": css(queSeLea(suave, sobreSuave, 3)),
    // Los campos son blancos, salvo que la letra del restaurante sea clara.
    "--campo": contraste(texto, BLANCO) >= 7 ? "#fff" : css(de("--c-bg-alt")),
  };
}
