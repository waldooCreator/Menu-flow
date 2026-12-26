import cliente from "./cliente";

/**
 * Administración de mesas y usuarios (SPEC-001 / SPEC-007) — solo admin.
 * Ninguno tiene DELETE a propósito: mesas y usuarios con historia se
 * desactivan, nunca se borran (toda venta conserva su mesa y su responsable).
 */

export function listarMesasAdmin() {
  return cliente.get("/mesas-admin/", { params: { page_size: 100 } }).then((r) => r.data.results);
}

export function guardarMesa(id, datos) {
  return id
    ? cliente.patch(`/mesas-admin/${id}/`, datos).then((r) => r.data)
    : cliente.post("/mesas-admin/", datos).then((r) => r.data);
}

/** El QR impreso anterior deja de valer — esa es justamente la utilidad. */
export function regenerarCodigoMesa(id) {
  return cliente.post(`/mesas-admin/${id}/regenerar-codigo/`).then((r) => r.data);
}

export function listarUsuarios() {
  return cliente.get("/usuarios/", { params: { page_size: 100 } }).then((r) => r.data.results);
}

export function guardarUsuario(id, datos) {
  return id
    ? cliente.patch(`/usuarios/${id}/`, datos).then((r) => r.data)
    : cliente.post("/usuarios/", datos).then((r) => r.data);
}

export function restablecerClave(id, password) {
  return cliente.post(`/usuarios/${id}/clave/`, { password }).then((r) => r.data);
}

/* --- Zonas del salón (SPEC-027, sección 1) -------------------------------- */

/** Todas, también las inactivas: el administrador tiene que poder reactivarlas. */
export function listarZonas() {
  return cliente.get("/zonas/", { params: { page_size: 100 } }).then((r) => r.data.results ?? r.data);
}

export function guardarZona(id, datos) {
  return id
    ? cliente.patch(`/zonas/${id}/`, datos).then((r) => r.data)
    : cliente.post("/zonas/", datos).then((r) => r.data);
}

/** Solo se borra vacía: con mesas responde 409 con `detalle` (se desactiva). */
export function borrarZona(id) {
  return cliente.delete(`/zonas/${id}/`).then((r) => r.data);
}

/** El orden completo de las zonas, no "subir/bajar": dos cambios seguidos no se pisan. */
export function reordenarZonas(ids) {
  return cliente.post("/zonas/reordenar/", { ids }).then((r) => r.data);
}

/** Las mesas de una zona en su orden nuevo; una que venga de otra zona queda movida. */
export function reordenarMesas(zona, ids) {
  return cliente.post("/mesas-admin/reordenar/", { zona, ids }).then((r) => r.data);
}

/* --- Roles y permisos (SPEC-027, sección 2) ------------------------------- */

/** Los permisos que existen, con nombre y explicación, en orden de pantalla. */
export function catalogoPermisos() {
  return cliente.get("/roles/catalogo/").then((r) => r.data);
}

/** Todos los roles, sin paginar: los de fábrica primero. */
export function listarRoles() {
  return cliente.get("/roles/").then((r) => r.data.results ?? r.data);
}

export function guardarRol(id, datos) {
  return id
    ? cliente.patch(`/roles/${id}/`, datos).then((r) => r.data)
    : cliente.post("/roles/", datos).then((r) => r.data);
}

/** Solo un rol a la medida y sin personas; si no, 400 con `detalle`. */
export function borrarRol(id) {
  return cliente.delete(`/roles/${id}/`).then((r) => r.data);
}
