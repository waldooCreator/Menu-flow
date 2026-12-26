import { defineStore } from "pinia";
import { pedirDesdeMesa, verificarPedido } from "../api/pedidos";
import { conLimite } from "../lib/conLimite";

/**
 * La mesa de esta visita (SPEC-027 §3). Se recuerda en `sessionStorage`, no
 * en `localStorage`: dura lo que dure la pestaña. Así recargar, o volver a
 * `/` desde un enlace, no convierte al cliente sentado en la mesa 7 en un
 * domicilio. Y como el teléfono guarda las pestañas por días, además vence: al
 * otro día, abrir la página desde la casa no debe sentarlo en la mesa de ayer.
 */
const CLAVE_MESA = "menuflow_mesa";
const VIDA_MESA_MS = 6 * 60 * 60 * 1000;
const SIN_MESA = { codigo: null, nombre: null, zona: null };

function mesaRecordada() {
  try {
    const { codigo = null, nombre = null, zona = null, desde = 0 } = JSON.parse(sessionStorage.getItem(CLAVE_MESA)) || {};
    return Date.now() - desde < VIDA_MESA_MS ? { codigo, nombre, zona } : SIN_MESA;
  } catch {
    // Ventana privada o almacenamiento bloqueado: se entra como domicilio.
    return SIN_MESA;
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
// Corto, porque la mesa puede ser ya de otras personas.
const REINTENTO_SOLO_MS = 5 * 60 * 1000;
// El mismo código QR sirve mientras el pedido no cambie: si el mesero ya leyó
// el primero, uno nuevo con lo mismo entraría como otro pedido.
const VIDA_QR_MS = 30 * 60 * 1000;
// Cuántos códigos se recuerdan: el de ahora y los que mostró antes de cambiar algo.
const MAX_CODIGOS = 4;
// Los mismos topes del servidor (`pedidos/pedido_directo.py`): mejor no dejar
// pasarse aquí que rechazar el pedido entero al enviarlo.
const MAX_CANTIDAD = 50;
export const MAX_OBSERVACION = 200;

// Si el navegador dejó guardar. En una ventana privada estricta no se puede.
let guardadoSeguro = false;
// Lo último que ESTA página dejó escrito: si ya no es eso, otra siguió adelante.
let copia = null;

function leerPedido() {
  try {
    copia = sessionStorage.getItem(CLAVE_PEDIDO);
    const guardado = JSON.parse(copia);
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
const observacionDe = (item) => [...item.observaciones, item.nota.trim()].filter(Boolean).join(", ");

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
      // tiene respuesta segura. { clave, mesa, mesaNombre, nombre, comentario, items, unidades, total, incierto, desde }
      envio: null,
      enviando: false,
      ultimoPedido: null, // { pedido, mesa, total, esperado } — el último que entró a cocina
      falloEnvio: null, // { motivo, detalle } — por qué no salió el último intento
      codigos: [], // [{ huella, texto, items, desde }] — los QR que ha mostrado
      codigosLeidos: 0, // sube cuando el mesero confirma uno: la página lo dice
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
        sessionStorage.setItem(CLAVE_MESA, JSON.stringify({ codigo, nombre, zona, desde: Date.now() }));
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
          copia = null;
          sessionStorage.removeItem(CLAVE_PEDIDO);
        } else {
          copia = JSON.stringify({
            guardado: Date.now(),
            items: this.items.map(({ plato, cantidad, observaciones, nota }) => ({
              id: plato.id, nombre: plato.nombre, cantidad, observaciones, nota,
            })),
            nombreCliente: this.nombreCliente,
            comentario: this.comentario,
            envio: this.envio,
            codigos: this.codigos,
          });
          sessionStorage.setItem(CLAVE_PEDIDO, copia);
        }
        guardadoSeguro = true;
      } catch {
        guardadoSeguro = false; // el pedido vale mientras no se recargue
      }
    },

    /**
     * Atrás puede devolver una página congelada, con el pedido de antes de pasar
     * por otra (escaneó otra mesa en la misma pestaña). Ese pedido quizás ya se
     * envió: `false` quiere decir que hay que recargar y no confiar en él.
     */
    estaAlDia() {
      try {
        return sessionStorage.getItem(CLAVE_PEDIDO) === copia
          && (mesaRecordada().codigo ?? null) === (this.mesaCodigo ?? null);
      } catch {
        return true;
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
      const porId = new Map(platos.map((p) => [p.id, p]));
      if (this.items.length) {
        // La página se volvió a montar sin recargar: el pedido sigue en memoria,
        // pero tiene que mirar los platos de la carta nueva.
        for (const i of this.items) i.plato = porId.get(i.plato.id) ?? { ...i.plato, disponible: false };
        return [];
      }
      const guardado = leerPedido();
      if (!guardado) return [];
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
      this.codigos = guardado.codigos ?? [];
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

    /**
     * El cliente ya dijo «Sí, enviar» hace poco y sigue en esa mesa: reintentar
     * solo es seguro. Si se cambió de mesa no: la comida saldría para la otra.
     */
    puedeReintentarSolo() {
      return !!this.envio && !this.enviando && this.envio.mesa === this.mesaCodigo
        && Date.now() - (this.envio.desde ?? 0) < REINTENTO_SOLO_MS;
    },

    /**
     * El envío que quedó en duda en OTRA mesa lo resuelve una persona: el mesero
     * le dice al cliente si llegó. Si llegó, sale del carrito; si no, queda para
     * enviarlo desde donde está ahora.
     */
    resolverEnvio(llego) {
      const { envio } = this;
      if (!envio || this.enviando) return;
      this.envio = null;
      this.falloEnvio = null;
      if (llego) this.descontarEnviado(envio.items);
    },

    /** El código ya generado para este mismo pedido, o `null`. */
    qrVigente(huella) {
      const codigo = this.codigos.find((c) => c.huella === huella);
      return codigo && Date.now() - codigo.desde < VIDA_QR_MS ? codigo.texto : null;
    },

    recordarQr(huella, texto) {
      const items = this.items.map((i) => ({ plato: i.plato.id, cantidad: i.cantidad }));
      this.codigos = [
        { huella, texto, items, desde: Date.now() },
        ...this.codigos.filter((c) => c.huella !== huella),
      ].slice(0, MAX_CODIGOS);
    },

    /**
     * Pregunta si el mesero ya confirmó alguno de los códigos que se mostraron.
     * Lo confirmado sale del carrito: sin esto, la segunda ronda —o agregar una
     * gaseosa y mostrar otro código— volvía a pedir todo lo primero.
     *
     * Devuelve si hubo alguno. Sin red no dice nada: se sabrá la próxima vez.
     * El que el servidor ya no acepta (venció) se olvida: volver a mostrarlo
     * dejaría al mesero leyendo un código que siempre falla.
     */
    async revisarCodigos(ms = 8000) {
      const muertos = new Set();
      const pedidos = this.codigos.map(async (c) => {
        try {
          return (await conLimite(verificarPedido(c.texto), ms)).ya_usado ? c.texto : null;
        } catch (e) {
          if (e.response?.status === 400) muertos.add(c.texto);
          return null;
        }
      });
      const leidos = new Set((await Promise.all(pedidos)).filter(Boolean));
      const suyos = this.codigos.filter((c) => leidos.has(c.texto));
      if (!suyos.length) {
        if (muertos.size) this.codigos = this.codigos.filter((c) => !muertos.has(c.texto));
        return false;
      }
      // Los demás códigos repiten platos del que ya entró: no se vuelven a mostrar.
      this.codigos = [];
      for (const c of suyos) this.descontarEnviado(c.items);
      this.codigosLeidos += 1;
      return true;
    },

    agregar(plato) {
      const existente = this.items.find((i) => i.plato.id === plato.id);
      if (existente) existente.cantidad = Math.min(existente.cantidad + 1, MAX_CANTIDAD);
      else this.items.push({ plato, cantidad: 1, observaciones: [], nota: "" });
    },

    cambiarCantidad(platoId, delta) {
      const item = this.items.find((i) => i.plato.id === platoId);
      if (!item) return;
      item.cantidad = Math.min(item.cantidad + delta, MAX_CANTIDAD);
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
      if (existente) existente.cantidad = Math.min(existente.cantidad + item.cantidad, MAX_CANTIDAD);
      else this.items.splice(indice, 0, item);
    },

    /** Devuelve `false` si esa indicación ya no cabe. */
    alternarObservacion(platoId, texto) {
      const item = this.items.find((i) => i.plato.id === platoId);
      if (!item) return true;
      const i = item.observaciones.indexOf(texto);
      if (i !== -1) item.observaciones.splice(i, 1);
      else if (observacionDe(item).length + texto.length + 2 > MAX_OBSERVACION) return false;
      else item.observaciones.push(texto);
      return true;
    },

    /** Forma compacta para el endpoint de firma — solo IDs y cantidades (SPEC-002). */
    aItemsParaFirmar() {
      return this.items.map((i) => ({
        plato_id: i.plato.id,
        cantidad: i.cantidad,
        observacion: observacionDe(i),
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
        // Antes de que habilitaran la mesa pudo mostrar un código. Si el mesero
        // ya lo confirmó, esto es lo mismo dos veces: se dice y no se manda.
        if (this.codigos.length) {
          this.enviando = true;
          try {
            if (await this.revisarCodigos(4000)) return null;
          } finally {
            this.enviando = false;
          }
        }
        this.envio = {
          clave: nuevaClave(),
          mesa: this.mesaCodigo,
          mesaNombre: this.mesaNombre,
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
        // Un «200» que no viene de la cocina (el portal del wifi del local, un
        // proxy a medias) no es un pedido recibido: sin su número, no se sabe.
        if (!pedido?.pedido) throw new Error("respuesta que no es de la cocina");
        this.envio = null;
        this.codigos = [];
        this.ultimoPedido = { ...pedido, esperado: envio.total };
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
      this.codigos = [];
    },
  },
});
