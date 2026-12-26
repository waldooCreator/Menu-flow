/**
 * Le pone tope a una espera de red. Con la señal a medias una petición puede no
 * volver nunca, ni siquiera con un error: sin tope, lo que la espera («Un
 * momento…», «Avisando…», la carta) se queda así para siempre. La respuesta que
 * llegue después del tope ya no cuenta.
 */
export function conLimite(promesa, ms) {
  let reloj;
  const tope = new Promise((_, falla) => {
    reloj = setTimeout(() => falla(new Error("sin respuesta")), ms);
  });
  return Promise.race([promesa, tope]).finally(() => clearTimeout(reloj));
}
