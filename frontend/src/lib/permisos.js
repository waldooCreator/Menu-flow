/**
 * Permisos a la medida (SPEC-027 §2): qué permiso abre cada pantalla.
 *
 * Vive aparte del enrutador porque lo leen tres capas — la guardia de
 * rutas, la barra lateral y la columna de secciones de Ajustes — y las tres
 * tienen que decir lo mismo: un enlace que se ve y luego rebota es peor que
 * no verlo. Con una lista de códigos basta tener uno (como `TienePermiso`
 * en el backend). El backend es quien de verdad decide; esto es la mitad
 * visible.
 */

/** Cada sección de Ajustes con el permiso que la abre. */
export const PERMISOS_AJUSTES = {
  cobro: "admin.cobro",
  contacto: "admin.sitio",
  personal: "admin.personal",
  roles: "admin.personal",
  menu: "admin.menu",
  zonas: "admin.mesas",
  estaciones: "admin.estaciones",
  impresoras: "admin.impresoras",
  identidad: "admin.sitio",
  portada: "admin.sitio",
  textos: "admin.sitio",
  "realidad-aumentada": "admin.sitio",
  operacion: "admin.sitio",
  turnos: "admin.turnos",
};

/** El marco de Ajustes se abre con cualquiera de los permisos de administración. */
export const PERMISOS_ADMIN = [...new Set(Object.values(PERMISOS_AJUSTES))];

/** ¿Alcanzan estos permisos? Sin requisito, sí; con varios, basta uno. */
export function cumple(permisos, requisito) {
  if (!requisito) return true;
  const lista = Array.isArray(requisito) ? requisito : [requisito];
  return lista.some((codigo) => permisos.includes(codigo));
}
