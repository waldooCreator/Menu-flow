import { defineStore } from "pinia";
import { pedirDesdeMesa } from "../api/pedidos";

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
 * Identificador de un intento de envío (SPEC-028 §C). `randomUUID` solo existe
 * en HTTPS o localhost; en una prueba por la red del local se arma a mano.
 */
function nuevaClave() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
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
      comentario: "", // de todo el pedido (alergias), no de un plato
      items: [], // [{ plato, cantidad, observaciones: string[], nota: string }]
      // Pedido directo (SPEC-028 §C): lo que se mandó a cocina y todavía no
      // tiene respuesta segura. { clave, mesa, nombre, items, unidades, total, incierto }
      envio: null,
      enviando: false,
      ultimoPedido: null, // { pedido, mesa, total } — el último que entró a cocina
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

    /**
     * «Enviar a cocina» (SPEC-028 §C). La `clave` y la lista se fijan UNA vez
     * por intento. Si la red falla no se sabe si el pedido alcanzó a llegar,
     * así que se guardan las dos y reintentar manda exactamente lo mismo: el
     * servidor reconoce la clave y no lo duplica.
     *
     * Devuelve `{ok: true, pedido}` o `{ok: false, motivo, detalle}`, con
     * `motivo` = "red" | "no_habilitada" | "agotado" | "otro". No lanza.
     */
    async enviarACocina() {
      if (this.enviando) return null;
      if (!this.envio) {
        if (!this.items.length) return null;
        this.envio = {
          clave: nuevaClave(),
          mesa: this.mesaCodigo,
          nombre: this.nombreCliente,
          comentario: this.comentario.trim(),
          items: this.aItemsParaFirmar().map(({ plato_id, ...resto }) => ({ plato: plato_id, ...resto })),
          unidades: this.totalUnidades,
          total: this.totalPrecio,
          incierto: false,
        };
      }
      const envio = this.envio;
      this.enviando = true;
      try {
        const pedido = await pedirDesdeMesa(envio.mesa, {
          clave: envio.clave, nombreCliente: envio.nombre, comentario: envio.comentario, items: envio.items,
        });
        this.envio = null;
        this.ultimoPedido = pedido;
        this.descontarEnviado(envio.items);
        if (this.comentario.trim() === envio.comentario) this.comentario = "";
        return { ok: true, pedido };
      } catch (e) {
        const status = e.response?.status;
        const { detalle = "", codigo = "", platos = [] } = e.response?.data ?? {};
        // Sin respuesta, o con el servidor fallando a medias: pudo haber entrado.
        if (!status || status >= 500 || status === 408) {
          envio.incierto = true;
          return { ok: false, motivo: "red", detalle: "" };
        }
        // Respuesta clara de que NO entró: el próximo intento es otro pedido.
        this.envio = null;
        if (status === 409 && codigo === "agotado") {
          const marcados = this.marcarAgotados(platos);
          return { ok: false, motivo: "agotado", detalle: marcados ? "" : detalle };
        }
        if (status === 403) return { ok: false, motivo: "no_habilitada", detalle };
        return { ok: false, motivo: "otro", detalle };
      } finally {
        this.enviando = false;
      }
    },

    /**
     * Saca del carrito lo que ya está en cocina. Se resta en vez de vaciar:
     * si alcanzó a agregar algo mientras se enviaba, eso todavía no se pidió.
     */
    descontarEnviado(enviados) {
      for (const { plato, cantidad } of enviados) {
        const item = this.items.find((i) => i.plato.id === plato);
        if (item) item.cantidad -= cantidad;
      }
      this.items = this.items.filter((i) => i.cantidad > 0);
      if (!this.items.length) this.vaciar();
    },

    /**
     * El plato del carrito es el mismo objeto del menú: marcarlo aquí lo deja
     * «Agotado» en las dos partes. Devuelve cuántos encontró.
     */
    marcarAgotados(ids) {
      const agotados = new Set(ids.map(String));
      const suyos = this.items.filter((i) => agotados.has(String(i.plato.id)));
      for (const i of suyos) i.plato.disponible = false;
      return suyos.length;
    },

    quitarAgotados() {
      this.items = this.items.filter((i) => i.plato.disponible);
    },

    vaciar() {
      this.items = [];
      this.nombreCliente = "";
      this.comentario = "";
    },
  },
});
