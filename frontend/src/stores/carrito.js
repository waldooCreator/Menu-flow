import { defineStore } from "pinia";

/**
 * La mesa de esta visita (SPEC-027 §3). Se recuerda en `sessionStorage`, no
 * en `localStorage`: dura lo que dure la pestaña. Así recargar, o volver a
 * `/` desde un enlace, no convierte al cliente sentado en la mesa 7 en un
 * domicilio; y mañana, en otra visita, no aparece sentado en una mesa vieja.
 */
const CLAVE_MESA = "menuflow_mesa";

function mesaRecordada() {
  try {
    const { codigo = null, nombre = null, zona = null } = JSON.parse(sessionStorage.getItem(CLAVE_MESA)) || {};
    return { codigo, nombre, zona };
  } catch {
    // Ventana privada o almacenamiento bloqueado: se entra como domicilio.
    return { codigo: null, nombre: null, zona: null };
  }
}

/**
 * Carrito en memoria únicamente — como manda SPEC-002: el pedido no existe
 * en base de datos hasta que el mesero lo confirma. Recargar la página lo
 * pierde, a propósito. (La MESA sí se recuerda, ver arriba: no es el pedido.)
 */
export const useCarritoStore = defineStore("carrito", {
  state: () => {
    const mesa = mesaRecordada();
    return {
      mesaCodigo: mesa.codigo,
      mesaNombre: mesa.nombre,
      mesaZona: mesa.zona,
      nombreCliente: "",
      items: [], // [{ plato, cantidad, observaciones: string[], nota: string }]
    };
  },

  getters: {
    totalUnidades: (s) => s.items.reduce((n, i) => n + i.cantidad, 0),
    totalPrecio: (s) => s.items.reduce((t, i) => t + i.plato.precio * i.cantidad, 0),
    itemsAgotados: (s) => s.items.filter((i) => !i.plato.disponible),
    nombresAgotados: (s) => s.items
      .filter((i) => !i.plato.disponible)
      .map((i) => i.plato.nombre),
    /** Cuántas unidades de un plato hay en el carrito (0 si no está). */
    cantidadDe: (s) => (platoId) =>
      s.items.find((i) => i.plato.id === platoId)?.cantidad ?? 0,
  },

  actions: {
    fijarMesa(codigo, nombre, zona = null) {
      this.mesaCodigo = codigo;
      this.mesaNombre = nombre;
      this.mesaZona = zona;
      try {
        sessionStorage.setItem(CLAVE_MESA, JSON.stringify({ codigo, nombre, zona }));
      } catch {
        // Sin almacenamiento la mesa vale mientras no se recargue.
      }
    },

    /** El QR escaneado ya no vale (mesa desactivada o código regenerado). */
    olvidarMesa() {
      this.mesaCodigo = null;
      this.mesaNombre = null;
      this.mesaZona = null;
      try {
        sessionStorage.removeItem(CLAVE_MESA);
      } catch {
        // Nada que limpiar.
      }
    },

    agregar(plato) {
      const existente = this.items.find((i) => i.plato.id === plato.id);
      if (existente) existente.cantidad += 1;
      else this.items.push({ plato, cantidad: 1, observaciones: [], nota: "" });
    },

    cambiarCantidad(platoId, delta) {
      const item = this.items.find((i) => i.plato.id === platoId);
      if (!item) return;
      item.cantidad += delta;
      if (item.cantidad <= 0) {
        this.items = this.items.filter((i) => i.plato.id !== platoId);
      }
    },

    alternarObservacion(platoId, texto) {
      const item = this.items.find((i) => i.plato.id === platoId);
      if (!item) return;
      const i = item.observaciones.indexOf(texto);
      if (i === -1) item.observaciones.push(texto);
      else item.observaciones.splice(i, 1);
    },

    /** Forma compacta para el endpoint de firma — solo IDs y cantidades (SPEC-002). */
    aItemsParaFirmar() {
      return this.items.map((i) => ({
        plato_id: i.plato.id,
        cantidad: i.cantidad,
        observacion: [...i.observaciones, i.nota].filter(Boolean).join(", "),
      }));
    },

    vaciar() {
      this.items = [];
      this.nombreCliente = "";
    },
  },
});
