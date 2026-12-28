import cliente from "./cliente";

/**
 * En qué mesa está este celular (SPEC-029): `{codigo, nombre, zona}`. El pase lo
 * dejó el servidor al leer el QR, en una galleta que esta página no ve. Sin él,
 * 403: hay que escanear.
 */
export function miVisita() {
  return cliente.get("/visita/").then((r) => r.data);
}

/** Mesas activas — para que el mesero elija cuando el QR no trae mesa. */
export function listarMesas() {
  return cliente.get("/mesas/").then((r) => r.data);
}

/**
 * El salón (SPEC-012). Devuelve `{mesas, domicilios}`:
 *
 * - `mesas` — la rejilla de mesas físicas con su estado y el total de su cuenta
 * - `domicilios` — su propia zona, **sin tope**. Cada uno trae si ya está
 *   cobrado y si sigue pendiente de entregar, porque son cosas independientes
 */
export function listarSalon() {
  return cliente.get("/mesas/salon/").then((r) => r.data);
}


/**
 * Apartar, liberar o revertir (SPEC-012). Acepta cualquier estado válido y
 * el backend no valida transiciones: el mesero manda. Eso es justamente lo
 * que hace que "Revertir" sea esta misma llamada con el estado anterior.
 */
export function cambiarEstadoMesa(codigo, estado, { revertir = false } = {}) {
  return cliente.post(`/mesas/${codigo}/estado/`, { estado, revertir }).then((r) => r.data);
}

/**
 * Público — arma y firma el QR. No crea nada en base de datos (SPEC-002).
 * `esDomicilio` marca el pedido a distancia: va sin mesa, y al confirmarlo
 * el sistema no la pide.
 */
export function firmarPedido(mesaCodigo, nombreCliente, items, esDomicilio = false,
                             telefono = "", direccion = "", comentario = "") {
  return cliente
    .post("/pedidos/firmar/", {
      mesa: mesaCodigo,
      cliente: nombreCliente,
      items,
      es_domicilio: esDomicilio,
      // Solo viajan en domicilios (SPEC-019): un QR de mesa pesa igual que antes.
      telefono,
      direccion,
      comentario,
    })
    .then((r) => r.data.texto);
}

/** Público — resuelve el QR para mostrarlo al mesero antes de confirmar. */
export function verificarPedido(texto) {
  return cliente.post("/pedidos/verificar/", { texto }).then((r) => r.data);
}

/**
 * Requiere sesión — solo aquí se crea el pedido de verdad (ADR-002).
 * `mesa` solo hace falta si el QR no la traía (el cliente no entró
 * escaneando el código de su mesa).
 */
export function confirmarPedido(texto, mesa = "", medioPago = null, costoEnvio = null) {
  // `medioPago` activa el atajo de "cobrar al finalizar" (SPEC-004): el
  // pedido entra a cocina y la cuenta se cierra en la misma llamada.
  // `costoEnvio` (SPEC-013/025): solo aplica a domicilios; el mesero lo
  // indica al confirmar el QR.
  return cliente
    .post("/pedidos/confirmar/", { texto, mesa, medio_pago: medioPago, costo_envio: costoEnvio })
    .then((r) => r.data);
}

/** Solo las del mesero autenticado (SPEC-006) — nunca las de otro. */
export function listarNotificaciones() {
  return cliente.get("/pedidos/notificaciones/").then((r) => r.data);
}

export function marcarNotificacionLeida(id) {
  return cliente.post(`/pedidos/notificaciones/${id}/leer/`).then((r) => r.data);
}

/** El mesero recogió y llevó a la mesa: cierra la venta y apaga sus notificaciones. */
export function entregarPedido(pedidoId) {
  return cliente.post(`/pedidos/${pedidoId}/entregar/`).then((r) => r.data);
}

/* --- Novedades sobre pedidos ya enviados (SPEC-011) ---------------------- */

/** Pedidos en curso. Incluye los que quedaron sin mesa tras liberarla. */
export function listarPedidosActivos() {
  return cliente.get("/pedidos/").then((r) => r.data);
}

/** Mover a otra mesa, o pasar a domicilio: son la misma operación. */
export function cambiarDestino(pedidoId, { mesa = null, esDomicilio = false } = {}) {
  return cliente
    .post(`/pedidos/${pedidoId}/destino/`, { mesa, es_domicilio: esDomicilio })
    .then((r) => r.data);
}

export function agregarItem(pedidoId, platoId, cantidad = 1, observacion = "") {
  return cliente
    .post(`/pedidos/${pedidoId}/items/agregar/`, { plato_id: platoId, cantidad, observacion })
    .then((r) => r.data);
}

export function quitarItem(pedidoId, detalleId) {
  return cliente
    .post(`/pedidos/${pedidoId}/items/quitar/`, { detalle_id: detalleId })
    .then((r) => r.data);
}

export function cambiarCantidadItem(pedidoId, detalleId, cantidad) {
  return cliente
    .post(`/pedidos/${pedidoId}/items/cantidad/`, { detalle_id: detalleId, cantidad })
    .then((r) => r.data);
}

export function cambiarObservacionItem(pedidoId, detalleId, observacion) {
  return cliente
    .post(`/pedidos/${pedidoId}/items/observacion/`, { detalle_id: detalleId, observacion })
    .then((r) => r.data);
}

/**
 * Aplica VARIOS cambios de un pedido en una sola transacción (SPEC-011).
 *
 * La pantalla acumula las ediciones y las manda juntas al confirmar. El
 * backend las aplica todas o ninguna: aplicar la mitad dejaría el pedido
 * peor que antes de tocarlo.
 */
export function editarPedidoLote(pedidoId, operaciones) {
  return cliente
    .post(`/pedidos/${pedidoId}/editar/`, { operaciones })
    .then((r) => r.data);
}

/* --- Llamado al mesero (SPEC-027, sección 4) ----------------------------- */

/**
 * Público — el cliente llama desde el QR de su mesa. `motivo` es
 * "atencion" o "cuenta". Idempotente: si ya hay uno pendiente devuelve ese.
 * Responde `{id, motivo, estado, creado, atendido_en, a_tu_mesero}`, con
 * `estado` = pendiente → en_camino → atendido (SPEC-028); un 429
 * trae `{detalle, reintentar_en}` (segundos) y llega como error de axios.
 */
export function llamarMesero(codigo, motivo = "atencion") {
  return cliente.post(`/mesas/${codigo}/llamar/`, { motivo }).then((r) => r.data);
}

/** Público — el último llamado de la mesa (`null` si nunca llamó). */
export function estadoLlamado(codigo) {
  return cliente.get(`/mesas/${codigo}/llamado/`).then((r) => r.data.llamado);
}

/**
 * Personal — los dirigidos a mí, los que no tienen destinatario y los que yo
 * llevo en camino, el más viejo primero. Cada uno trae `estado`, `para_mi` y `mio`.
 */
export function listarLlamados() {
  return cliente.get("/llamados/").then((r) => r.data);
}

/** Personal — «Ya los atendí»: cierra el llamado. Un 409 quiere decir que lo tiene otro o ya se cerró. */
export function atenderLlamado(id) {
  return cliente.post(`/llamados/${id}/atender/`).then((r) => r.data);
}

/* --- Mesero de la mesa y pedido directo (SPEC-028, secciones B, C y D) ---- */

/**
 * Personal — «Voy en camino»: el cliente lo ve en su teléfono y la mesa queda
 * ligada a quien responde. Un 409 quiere decir que otro ya va o ya la atendió.
 * «Ya los atendí» es `atenderLlamado`, de arriba.
 */
export function marcarEnCamino(id) {
  return cliente.post(`/llamados/${id}/en-camino/`).then((r) => r.data);
}

/**
 * Público — `{activo, habilitado, carrito}`: si el local usa el modo, si esta
 * mesa ya puede pedir y lo que va en el carrito de la mesa (`null` si sigue en
 * `version`). 403 `visita_terminada`: el pase ya no sirve.
 */
export function estadoPedidoDirecto(codigo, version) {
  return cliente.get(`/mesas/${codigo}/pedido-directo/`, { params: { version } }).then((r) => r.data);
}

/* --- El carrito de la mesa (SPEC-029, C) ----------------------------------- */

/** Lo mío, con la cantidad final: repetirlo no suma. Devuelve el carrito de todos. */
export function guardarEnCarritoMesa(codigo, cambios) {
  return cliente.post(`/mesas/${codigo}/carrito/`, cambios, { timeout: 12000 }).then((r) => r.data);
}

/** `accion`: "quitar" (también lo de otra persona) o "devolver". */
export function moverRenglonMesa(codigo, accion, renglon) {
  return cliente.post(`/mesas/${codigo}/carrito/${accion}/`, { renglon }, { timeout: 12000 }).then((r) => r.data);
}

/**
 * Personal — deja (o deja de dejar) que la mesa pida sola. Liga la mesa a
 * quien la habilita y cierra su llamado. 409 si el modo está apagado en Ajustes.
 */
export function habilitarPedidoDirecto(codigo, habilitado) {
  return cliente.post(`/mesas/${codigo}/habilitar-pedido/`, { habilitado }).then((r) => r.data);
}

/** Personal — la mesa pasa a ser mía aunque la atendiera otro. */
export function tomarMesa(codigo) {
  return cliente.post(`/mesas/${codigo}/tomar/`).then((r) => r.data);
}

/**
 * Público — «Enviar a cocina» lo de toda la mesa. `clave` identifica el intento:
 * repetirlo con la misma devuelve el mismo pedido, no crea otro. `version` es la
 * del carrito que se vio al confirmar: si cambió, 409 y no se envía.
 *
 * Con tiempo límite: sin él, una red a medias deja el botón en «Enviando…»
 * para siempre, y con la `clave` reintentar no cuesta nada.
 */
export function pedirDesdeMesa(codigo, { clave, version }) {
  return cliente.post(`/mesas/${codigo}/pedir/`, { clave, version }, { timeout: 20000 }).then((r) => r.data);
}
