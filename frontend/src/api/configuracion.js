import cliente from "./cliente";

/** GET público — {clave: valor}. Lo usa la página del cliente. */
export function obtenerConfiguracionPublica() {
  return cliente.get("/configuracion/publica/").then((r) => r.data);
}

/**
 * CRUD completo — requiere sesión. Lo usa el panel de administración.
 *
 * Sigue las páginas: el servidor entrega de a 100 y ya van ~90 parámetros.
 * Con una sola petición, el 101 nunca aparecería en Ajustes (SPEC-027).
 */
export async function listarParametros() {
  const todos = [];
  for (let pagina = 1; ; pagina++) {
    const { data } = await cliente.get("/configuracion/", { params: { page_size: 100, page: pagina } });
    todos.push(...data.results);
    if (!data.next) return todos;
  }
}

export function actualizarParametro(id, cambios) {
  return cliente.patch(`/configuracion/${id}/`, cambios).then((r) => r.data);
}

/** Sube la imagen de un parámetro (multipart). */
export function subirImagenParametro(id, archivo) {
  const forma = new FormData();
  forma.append("imagen", archivo);
  return cliente.patch(`/configuracion/${id}/`, forma).then((r) => r.data);
}
