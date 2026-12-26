/**
 * El segundo toque de un doble toque no puede caer en lo que apareció con el
 * primero. «Enviar a cocina» deja «Sí, enviar» en el mismo lugar: dos toques
 * seguidos se saltaban la confirmación; y «Llamar al mesero» abría la hoja y la
 * cerraba enseguida, porque el segundo caía en el fondo.
 *
 * Se ignora por un instante, no se bloquea: quien lee y decide no lo nota. El
 * teclado (`detail` 0) no hace doble toque y pasa siempre.
 */
const INSTANTE_MS = 450;

export function useDobleToque() {
  let desde = performance.now();
  return {
    reiniciar() { desde = performance.now(); },
    frenar(evento) {
      if (evento.detail === 0 || performance.now() - desde > INSTANTE_MS) return;
      evento.preventDefault();
      evento.stopImmediatePropagation();
    },
  };
}
