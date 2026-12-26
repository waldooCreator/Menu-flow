/**
 * Lo que está abierto encima de la pantalla —hojas, el menú del teléfono, una
 * pregunta—, con lo de arriba al final.
 *
 * Sirve para dos cosas que cada pieza resolvía por su lado, o no resolvía:
 * que Escape cierre solo la de encima, y que el botón «Atrás» del teléfono
 * también. Antes, quien tocaba «Atrás» con una cuenta abierta no la cerraba:
 * se iba de la pantalla y perdía lo que llevaba.
 */
const capas = [];

/** Anota una capa y cómo se cierra; devuelve con qué quitarla. */
export function abrirCapa(cerrar) {
  const capa = { cerrar };
  capas.push(capa);
  return {
    esLaDeEncima: () => capas.at(-1) === capa,
    quitar() {
      const i = capas.indexOf(capa);
      if (i !== -1) capas.splice(i, 1);
    },
  };
}

/* --- El botón «Atrás» ----------------------------------------------------- */

let porAtras = false;

/** La avisa el enrutador antes de cada cambio de página que viene del historial. */
export function anotarAtras() {
  porAtras = true;
}

/**
 * Lo que la guardia que llegue primero hace con un «Atrás»: `"capa"` si había
 * algo abierto encima (y ya se está cerrando: la página no cambia), `"atras"`
 * si es para irse de verdad, `null` si el cambio no lo pidió ese botón.
 */
export function tomarAtras() {
  if (!porAtras) return null;
  porAtras = false;
  const capa = capas.at(-1);
  capa?.cerrar();
  return capa ? "capa" : "atras";
}
