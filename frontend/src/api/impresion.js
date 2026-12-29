import cliente from "./cliente";

/**
 * Impresoras (SPEC-028 §A).
 *
 * El servidor está en internet y no ve las impresoras del local: las ve un
 * computador de allá, con el programa que imprime (en la API, un «puente»).
 * Aquí se conecta ese computador, se agregan las impresoras y se dice en
 * cuál sale cada papel.
 */

const lista = (r) => r.data.results ?? r.data;

/* --- El computador que imprime ------------------------------------------- */

export function listarPuentes() {
  return cliente.get("/impresion/puentes/").then(lista);
}

/** Código de seis números para conectar un computador: `{codigo, vence_en}`. */
export function pedirCodigoPuente() {
  return cliente.post("/impresion/puentes/codigo/").then((r) => r.data);
}

export function quitarPuente(id) {
  return cliente.delete(`/impresion/puentes/${id}/`);
}

/* --- Impresoras ----------------------------------------------------------- */

export function listarImpresoras() {
  return cliente.get("/impresoras/", { params: { page_size: 100 } }).then(lista);
}

export function guardarImpresora(id, datos) {
  return id
    ? cliente.patch(`/impresoras/${id}/`, datos).then((r) => r.data)
    : cliente.post("/impresoras/", datos).then((r) => r.data);
}

export function borrarImpresora(id) {
  return cliente.delete(`/impresoras/${id}/`);
}

export function probarImpresora(id) {
  return cliente.post(`/impresoras/${id}/probar/`).then((r) => r.data);
}

/* --- Quién imprime dónde -------------------------------------------------- */

/** `{estaciones: [{id, nombre, impresora, usa_pantalla}], caja: {impresora, papeles}}`. */
export function obtenerLugares() {
  return cliente.get("/impresion/lugares/").then((r) => r.data);
}

export function guardarLugarEstacion(id, datos) {
  return cliente.patch(`/impresion/lugares/estacion/${id}/`, datos).then((r) => r.data);
}

export function guardarLugarCaja(datos) {
  return cliente.patch("/impresion/lugares/caja/", datos).then((r) => r.data);
}

/* --- Papeles que no salieron ---------------------------------------------- */

export function listarFallidos() {
  return cliente.get("/impresion/trabajos/", { params: { estado: "fallido" } }).then(lista);
}

/** Con `impresora`, el papel sale por esa otra y no por la que falló. */
export function reintentarTrabajo(id, impresora = null) {
  return cliente
    .post(`/impresion/trabajos/${id}/reintentar/`, impresora ? { impresora } : {})
    .then((r) => r.data);
}

export function descartarTrabajo(id) {
  return cliente.post(`/impresion/trabajos/${id}/descartar/`).then((r) => r.data);
}

/* --- Imprimir a mano ------------------------------------------------------ */

/**
 * Manda un papel a su impresora: `comanda`, `cuenta`, `recibo`, `domicilio`
 * o `cierre_turno`, con el id de lo que se imprime. Si ya había salido, el
 * servidor lo marca «COPIA». Que esto falle nunca debe frenar un cobro ni
 * un cierre: quien lo llama avisa y sigue.
 */
export function imprimir(papel, id, extra = {}) {
  return cliente.post("/impresion/imprimir/", { papel, id, ...extra }).then((r) => r.data);
}

/**
 * El programa que imprime. Para Windows es un solo .exe con el número puesto en
 * el nombre: doble clic y queda. Para los demás, un .zip con instrucciones. Se
 * baja con la sesión puesta (un enlace directo no la lleva).
 */
export async function descargarPrograma({ windows = false, codigo = "" } = {}) {
  const { data, headers } = await cliente.get("/impresion/programa/", {
    responseType: "blob", params: windows ? { sistema: "windows", codigo } : {},
  });
  const url = URL.createObjectURL(data);
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = headers["content-disposition"]?.match(/filename="([^"]+)"/)?.[1] ?? "menuflow-impresion.zip";
  document.body.append(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
