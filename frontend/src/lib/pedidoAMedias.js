/**
 * El pedido que un mesero dejó a medias en «Crear pedido», guardado en este
 * aparato y solo mientras la pestaña siga abierta. Uno por mesa: puede ir
 * tomando dos a la vez.
 *
 * Dura media hora: pasado ese tiempo en la mesa puede haber otra gente, y un
 * pedido ajeno que aparece solo es peor que uno perdido.
 */
const VIGENCIA_MS = 30 * 60_000;
const clave = (usuario) => `menuflow_pedido_${usuario}`;

function leerTodos(usuario) {
  try {
    const todos = JSON.parse(sessionStorage.getItem(clave(usuario))) ?? {};
    return Object.fromEntries(Object.entries(todos).filter(([, p]) => Date.now() - p.cuando < VIGENCIA_MS));
  } catch {
    return {};
  }
}

function escribir(usuario, todos) {
  try {
    sessionStorage.setItem(clave(usuario), JSON.stringify(todos));
  } catch {
    // Sin almacenamiento solo se pierde la comodidad de recuperarlo.
  }
}

/** `{ mesa, cliente, items: [{ plato (id), cantidad, observaciones, nota }] }` */
export function guardarAMedias(usuario, pedido) {
  escribir(usuario, { ...leerTodos(usuario), [pedido.mesa]: { ...pedido, cuando: Date.now() } });
}

export function borrarAMedias(usuario, mesa) {
  const { [mesa]: _fuera, ...resto } = leerTodos(usuario);
  escribir(usuario, resto);
}

/** El de esa mesa; sin decir cuál, el último que se estaba armando. */
export function leerAMedias(usuario, mesa = null) {
  const todos = leerTodos(usuario);
  if (mesa !== null) return todos[mesa] ?? null;
  return Object.values(todos).sort((a, b) => b.cuando - a.cuando)[0] ?? null;
}
