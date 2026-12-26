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
 * El pedido a medio armar. Los teléfonos recargan la pestaña solos (poca
 * memoria, mala señal, un dedo de más), y volver a escoger diez platos es
 * perder al cliente. Va en `sessionStorage`, como la mesa: dura esta visita.
 *
 * De cada plato se guarda SOLO qué es y cómo lo quiere. El precio, la foto y
 * si queda disponible salen siempre de la carta que acaba de llegar.
 */
const CLAVE_PEDIDO = "menuflow_pedido";
// Una pestaña olvidada desde el almuerzo no debe ofrecer ese pedido en la cena.
const VIDA_PEDIDO_MS = 4 * 60 * 60 * 1000;
// Pasado este rato, un envío sin respuesta ya no se reintenta solo: se pregunta.
const REINTENTO_SOLO_MS = 10 * 60 * 1000;
// El mismo código QR sirve mientras el pedido no cambie: si el mesero ya leyó
// el primero, uno nuevo con lo mismo entraría como otro pedido.
const VIDA_QR_MS = 30 * 60 * 1000;

// Si el navegador dejó guardar. En una ventana privada estricta no se puede.
let guardadoSeguro = false;

function leerPedido() {
  try {
    const guardado = JSON.parse(sessionStorage.getItem(CLAVE_PEDIDO));
    if (!guardado || !Array.isArray(guardado.items)) return null;
    if (Date.now() - guardado.guardado > VIDA_PEDIDO_MS) return null;
    return guardado;
  } catch {
    return null;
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
 * El carrito vive en el teléfono — como manda SPEC-002, el pedido no existe en
 * base de datos hasta que el mesero lo confirma o la mesa lo envía. Recargar no
 * lo pierde: `guardar` deja una copia en la pestaña y `retomar` la recupera.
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
      // tiene respuesta segura. { clave, mesa, nombre, items, unidades, total, incierto, desde }
      envio: null,
      enviando: false,
      ultimoPedido: null, // { pedido, mesa, total } — el último que entró a cocina
      falloEnvio: null, // { motivo, detalle } — por qué no salió el último intento
      qr: null, // { huella, texto, desde } — el último código generado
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

    /**
     * Deja una copia del pedido en la pestaña. Lo llama la página con cada
     * cambio y `enviarACocina` justo antes de salir a la red: si la recarga
     * cae en medio del envío, la `clave` ya está a salvo.
     */
    guardar() {
      try {
        if (!this.items.length && !this.envio && !this.comentario.trim()) {
          sessionStorage.removeItem(CLAVE_PEDIDO);
        } else {
          sessionStorage.setItem(CLAVE_PEDIDO, JSON.stringify({
            guardado: Date.now(),
            items: this.items.map(({ plato, cantidad, observaciones, nota }) => ({
              id: plato.id, nombre: plato.nombre, cantidad, observaciones, nota,
            })),
            nombreCliente: this.nombreCliente,
            comentario: this.comentario,
            envio: this.envio,
            qr: this.qr,
          }));
        }
        guardadoSeguro = true;
      } catch {
        guardadoSeguro = false; // el pedido vale mientras no se recargue
      }
    },

    /** Si recargar ahora conserva el pedido. */
    sobreviveRecarga() {
      this.guardar();
      return guardadoSeguro;
    },

    /**
     * Recupera el pedido con los platos de la carta recién cargada. Devuelve
     * los nombres de los que ya no están en ella.
     *
     * Un envío sin respuesta vuelve con su MISMA clave y su misma lista: si
     * había llegado, el servidor contesta con ese pedido y no crea otro.
     */
    retomar(platos) {
      const guardado = leerPedido();
      if (!guardado || this.items.length) return [];
      const porId = new Map(platos.map((p) => [p.id, p]));
      this.items = guardado.items
        .filter((i) => porId.has(i.id) && i.cantidad > 0)
        .map((i) => ({
          plato: porId.get(i.id),
          cantidad: i.cantidad,
          observaciones: i.observaciones ?? [],
          nota: i.nota ?? "",
        }));
      this.nombreCliente = guardado.nombreCliente ?? "";
      this.comentario = guardado.comentario ?? "";
      this.qr = guardado.qr ?? null;
      if (guardado.envio) {
        const { items } = guardado.envio;
        const completos = items.every((i) => porId.has(i.plato));
        this.envio = {
          ...guardado.envio,
          total: completos
            ? items.reduce((t, i) => t + porId.get(i.plato).precio * i.cantidad, 0)
            : guardado.envio.total,
          incierto: true,
        };
      }
      return guardado.items.filter((i) => !porId.has(i.id)).map((i) => i.nombre);
    },

    /** El cliente ya dijo «Sí, enviar» hace poco: reintentar solo es seguro. */
    puedeReintentarSolo() {
      return !!this.envio && !this.enviando && Date.now() - (this.envio.desde ?? 0) < REINTENTO_SOLO_MS;
    },

    /** El código ya generado para este mismo pedido, o `null`. */
    qrVigente(huella) {
      return this.qr?.huella === huella && Date.now() - this.qr.desde < VIDA_QR_MS ? this.qr.texto : null;
    },

    recordarQr(huella, texto) {
      this.qr = { huella, texto, desde: Date.now() };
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

    quitar(platoId) {
      this.items = this.items.filter((i) => i.plato.id !== platoId);
    },

    /** «Deshacer»: vuelve a su lugar con sus indicaciones. */
    devolver(item, indice) {
      const existente = this.items.find((i) => i.plato.id === item.plato.id);
      if (existente) existente.cantidad += item.cantidad;
      else this.items.splice(indice, 0, item);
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
     * `motivo` = "red" | "no_habilitada" | "agotado" | "otro". No lanza. El
     * fallo queda también en `falloEnvio`: el reintento automático no tiene a
     * quién devolvérselo.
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
          desde: Date.now(),
        };
      }
      const envio = this.envio;
      this.enviando = true;
      this.falloEnvio = null;
      this.guardar();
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
          return this.fallar("red");
        }
        // Respuesta clara de que NO entró: el próximo intento es otro pedido.
        this.envio = null;
        if (status === 409 && codigo === "agotado") {
          const marcados = this.marcarAgotados(platos);
          return this.fallar("agotado", marcados ? "" : detalle);
        }
        if (status === 403) return this.fallar("no_habilitada", detalle);
        return this.fallar("otro", detalle);
      } finally {
        this.enviando = false;
        this.guardar();
      }
    },

    fallar(motivo, detalle = "") {
      this.falloEnvio = { motivo, detalle };
      return { ok: false, motivo, detalle };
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
      this.qr = null;
    },
  },
});
