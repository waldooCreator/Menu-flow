/**
 * Bloqueo del scroll de la página mientras hay una hoja abierta (SPEC-026, etapa 5; H5).
 *
 * Lleva la cuenta: cada hoja lo pide al abrirse y lo devuelve al cerrarse, y la página
 * vuelve a desplazarse solo cuando ya no queda ninguna. Va sobre `<html>` y no sobre
 * `<body>`, así no choca con el carrito y la barra lateral, que todavía escriben
 * `body.style.overflow` cada uno por su lado.
 *
 * `overflow: hidden` en la raíz no mueve la página: el desplazamiento se conserva y el
 * navegador solo deja de responder a la rueda y al dedo.
 */

let abiertas = 0;
let anterior = "";

export function bloquearScroll() {
  abiertas += 1;
  if (abiertas > 1) return;
  const raiz = document.documentElement;
  anterior = raiz.style.overflow;
  raiz.style.overflow = "hidden";
}

export function liberarScroll() {
  if (abiertas === 0) return;
  abiertas -= 1;
  if (abiertas === 0) document.documentElement.style.overflow = anterior;
}
