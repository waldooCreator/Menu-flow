import { PERMISOS_ADMIN, cumple } from "./permisos";

/**
 * Destinos del personal agrupados por tarea (SPEC-021). Cada uno dice qué
 * permiso lo abre (SPEC-027 §2) — el mismo `meta.permiso` de su ruta.
 *
 * Un grupo de un solo destino no lleva título en la barra («Ajustes» encima
 * de «Ajustes» no dice nada), así que ese destino se tiene que entender solo.
 */
export const GRUPOS = [
  {
    id: "servicio",
    titulo: "Servicio",
    destinos: [
      { ruta: "mesero-escaner", texto: "Recibir pedido", permiso: "servicio.pedidos", icono: "qr" },
      { ruta: "mesero-salon", texto: "Salón", permiso: "servicio.salon", icono: "salon" },
      { ruta: "mesero-pedidos", texto: "Pedidos", permiso: "servicio.pedidos", icono: "pedido" },
      { ruta: "mesero-cuentas", texto: "Cuentas", permiso: ["servicio.pedidos", "caja.cobrar"], icono: "cuenta" },
    ],
  },
  {
    id: "caja",
    titulo: "Caja",
    destinos: [
      { ruta: "mesero-caja", texto: "Turno", permiso: "caja.turnos", icono: "turno" },
      { ruta: "mesero-libro", texto: "Libro", permiso: "caja.libro", icono: "libro" },
      { ruta: "mesero-activos", texto: "Activos", permiso: "caja.libro", icono: "activos" },
    ],
  },
  {
    id: "negocio",
    titulo: "Negocio",
    destinos: [
      { ruta: "mesero-ventas", texto: "Ventas", permiso: "caja.libro", icono: "ventas" },
      { ruta: "mesero-reportes", texto: "Reportes", permiso: "caja.libro", icono: "reporte" },
      { ruta: "mesero-clientes", texto: "Clientes", permiso: "caja.clientes", icono: "clientes" },
    ],
  },
  {
    id: "cocina",
    titulo: "Cocina",
    destinos: [
      { ruta: "estacion-tablero", texto: "Tablero de cocina", permiso: "cocina.tablero", icono: "cocina" },
    ],
  },
  {
    id: "ajustes",
    titulo: "Ajustes",
    destinos: [
      { ruta: "admin-configuracion", texto: "Ajustes", permiso: PERMISOS_ADMIN, icono: "ajustes" },
    ],
  },
];

/** Solo lo que el rol permite; un grupo que se queda vacío no aparece. */
export function gruposVisibles(permisos = []) {
  return GRUPOS.map((grupo) => ({
    ...grupo,
    destinos: grupo.destinos.filter((destino) => cumple(permisos, destino.permiso)),
  })).filter((grupo) => grupo.destinos.length > 0);
}
