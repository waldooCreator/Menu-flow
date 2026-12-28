import { defineStore } from "pinia";
import { pedirDesdeMesa, verificarPedido } from "../api/pedidos";
import { conLimite } from "../lib/conLimite";
import { useCarritoMesaStore } from "./carritoMesa";
import { useMesaVivaStore } from "./mesaViva";

/**
 * El pedido a medio armar. Los teléfonos recargan la pestaña solos (poca
 * memoria, mala señal, un dedo de más), y volver a escoger diez platos es
 * perder al cliente. Va en `sessionStorage`: dura lo que dure la pestaña.
 *
 * De cada plato se guarda SOLO qué es y cómo lo quiere. El precio, la foto y
 * si queda disponible salen siempre de la carta que acaba de llegar.
 */
const CLAVE_PEDIDO = "menuflow_pedido";
// Una pestaña olvidada desde el almuerzo no debe ofrecer ese pedido en la cena.
const VIDA_PEDIDO_MS = 4 * 60 * 60 * 1000;
// Pasado este rato, un envío sin respuesta ya no se reintenta solo: se pregunta.
const REINTENTO_SOLO_MS = 5 * 60 * 1000;
// El mismo código QR sirve mientras el pedido no cambie: si el mesero ya leyó
// el primero, uno nuevo con lo mismo entraría como otro pedido.
const VIDA_QR_MS = 30 * 60 * 1000;
// Cuántos códigos se recuerdan: el de ahora y los que mostró antes de cambiar algo.
const MAX_CODIGOS = 4;
// Los mismos topes del servidor (`pedidos/carrito_mesa.py`): mejor no dejar
// pasarse aquí que rechazar el pedido entero al enviarlo.
export const MAX_CANTIDAD = 50;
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
  state: () => ({
    // La mesa en la que está este celular, según el servidor (SPEC-029). Sin
    // mesa es un domicilio, o alguien que solo mira la carta.
    mesaCodigo: null,
    mesaNombre: null,
    mesaZona: null,
    nombreCliente: "",
    comentario: "", // de todo el pedido (alergias), no de un plato
    items: [], // [{ plato, cantidad, observaciones: string[], nota: string }]
    // Pedido directo: lo que se mandó a cocina y todavía no tiene respuesta
    // segura. { clave, version, mesa, previo, total, incierto, desde }
    envio: null,
    enviando: false,
    ultimoPedido: null, // { pedido, total, esperado } — el último que entró a cocina
    falloEnvio: null, // { motivo, detalle } — por qué no salió el último intento
    codigos: [], // [{ huella, texto, items, desde }] — los QR que ha mostrado
    codigosLeidos: 0, // sube cuando el mesero confirma uno: la página lo dice
  }),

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
    },

    /** Es un domicilio, o el pase de la mesa ya no sirve. */
    olvidarMesa() {
      this.mesaCodigo = null;
      this.mesaNombre = null;
      this.mesaZona = null;
    },

    /** Se acabó la visita: lo que quedó sin pedir era de esa mesa. */
    terminarVisita() {
      this.vaciar();
      this.envio = null;
      this.falloEnvio = null;
      this.olvidarMesa();
      this.guardar();
    },

    /**
     * Deja una copia del pedido en la pestaña. Lo llama la página con cada
     * cambio y `enviarACocina` justo antes de salir a la red: si la recarga
     * cae en medio del envío, la `clave` ya está a salvo.
     */
    guardar() {
      const { base, baseComentario, yo, envioVisto } = useCarritoMesaStore();
      try {
        // `base` con algo: falta decirle al servidor que lo último se quitó. Sin
        // la copia, recargar ahora lo devolvería al pedido.
        if (!this.items.length && !this.envio && !this.comentario.trim() && !baseComentario && !Object.keys(base).length) {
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
            mesa: { base, baseComentario, yo, envioVisto },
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
     * por otra (volvió a escanear en la misma pestaña). Ese pedido quizás ya se
     * envió: `false` quiere decir que hay que recargar y no confiar en él.
     */
    estaAlDia() {
      try {
        return sessionStorage.getItem(CLAVE_PEDIDO) === copia;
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
     * Un envío sin respuesta vuelve con su MISMA clave: si había llegado, el
     * servidor contesta con ese pedido y no crea otro.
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
      if (guardado.envio) this.envio = { ...guardado.envio, incierto: true };
      // Lo que ya estaba en el carrito de la mesa, para no subirlo otra vez ni
      // revivir lo que alguien quitó mientras se recargaba.
      if (guardado.mesa) useCarritoMesaStore().$patch(guardado.mesa);
      return guardado.items.filter((i) => !porId.has(i.id)).map((i) => i.nombre);
    },

    /** El cliente ya dijo que sí hace poco: con la misma clave no se repite. */
    puedeReintentarSolo() {
      return !!this.envio && !this.enviando && Date.now() - (this.envio.desde ?? 0) < REINTENTO_SOLO_MS;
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
     * «Enviar a cocina» lo de toda la mesa (SPEC-029). Lo que se envía es el
     * carrito guardado en el servidor, en la versión que la persona vio: si
     * alguien lo cambió entretanto no sale, y se confirma otra vez.
     *
     * La `clave` se fija UNA vez por intento. Si la red falla no se sabe si el
     * pedido alcanzó a llegar, así que se guarda y reintentar manda la misma:
     * el servidor la reconoce y no lo duplica.
     *
     * Devuelve `{ok: true, pedido}` o `{ok: false, motivo, detalle}`, con
     * `motivo` = "red" | "guardar" | "cambio" | "no_habilitada" | "agotado" |
     * "otro". No lanza. El fallo queda también en `falloEnvio`: el reintento
     * automático no tiene a quién devolvérselo.
     */
    async enviarACocina() {
      if (this.enviando) return null;
      const deLaMesa = useCarritoMesaStore();
      if (!this.envio) {
        if (!deLaMesa.compartido || !deLaMesa.unidades) return null;
        const vista = deLaMesa.firmaAjena;
        this.enviando = true;
        try {
          // Antes de que habilitaran la mesa pudo mostrar un código. Si el mesero
          // ya lo confirmó, esto es lo mismo dos veces: se dice y no se manda.
          if (this.codigos.length && await this.revisarCodigos(4000)) return null;
          if (!(await deLaMesa.subir())) {
            // Con la mesa cerrada ya lo dijo quien rechazó el cambio.
            return deLaMesa.compartido ? this.fallar("guardar", deLaMesa.error) : null;
          }
        } finally {
          this.enviando = false;
        }
        // Al subir lo mío llegó también lo que otro acababa de cambiar: esa
        // lista no es la que la persona confirmó.
        if (deLaMesa.firmaAjena !== vista) return this.fallar("cambio");
        const { version, ultimo_envio } = deLaMesa.datos;
        this.envio = {
          clave: nuevaClave(),
          version,
          mesa: this.mesaCodigo,
          previo: ultimo_envio?.pedido ?? null,
          total: deLaMesa.total,
          incierto: false,
          desde: Date.now(),
        };
      }
      const envio = this.envio;
      this.enviando = true;
      this.falloEnvio = null;
      this.guardar();
      try {
        const pedido = await pedirDesdeMesa(envio.mesa, envio);
        // Un «200» que no viene de la cocina (el portal del wifi del local, un
        // proxy a medias) no es un pedido recibido: sin su número, no se sabe.
        if (!pedido?.pedido) throw new Error("respuesta que no es de la cocina");
        this.quedoEnCocina(pedido);
        // El carrito como quedó: de ahí sale qué era mío y ya no está por pedir.
        if (pedido.carrito) deLaMesa.aplicar(pedido.carrito);
        return { ok: true, pedido };
      } catch (e) {
        const status = e.response?.status;
        const { detalle = "", codigo = "", platos = [], carrito = null } = e.response?.data ?? {};
        // Sin respuesta, o con el servidor fallando a medias: pudo haber entrado.
        if (!status || status >= 500 || status === 408) {
          envio.incierto = true;
          // Quizás la consulta de cada 3 s ya contó en qué quedó.
          const ultimo = deLaMesa.datos?.ultimo_envio;
          if (ultimo && ultimo.pedido !== envio.previo) {
            this.resolverEnvio(ultimo, ultimo.comensal === deLaMesa.yo);
            return null;
          }
          return this.fallar("red");
        }
        // Respuesta clara de que NO entró: el próximo intento es otro pedido.
        this.envio = null;
        if (codigo === "visita_terminada") {
          // Si se cambió de mesa, el pase de ahora sirve: lo que no salió fue
          // lo que quiso enviar desde la otra.
          if (envio.mesa === this.mesaCodigo) useMesaVivaStore().terminar();
          else return this.fallar("otro", "Lo que envió desde la otra mesa no alcanzó a llegar. Dígaselo a su mesero.");
          return null;
        }
        if (carrito) {
          deLaMesa.aplicar(carrito);
          // Otra persona lo envió primero: eso ya lo dice su propio aviso.
          if ((carrito.ultimo_envio?.pedido ?? null) !== envio.previo) return null;
          return this.fallar("cambio");
        }
        if (codigo === "agotado") {
          this.marcarAgotados(platos);
          deLaMesa.marcarAgotados(platos);
          return this.fallar("agotado", detalle);
        }
        if (status === 403) return this.fallar("no_habilitada", detalle);
        return this.fallar("otro", detalle);
      } finally {
        this.enviando = false;
        this.guardar();
      }
    },

    /** Entró: lo dijo la respuesta, o el carrito de la mesa si esa se perdió. */
    quedoEnCocina({ pedido, total }) {
      const esperado = this.envio?.total ?? total;
      this.envio = null;
      this.falloEnvio = null;
      this.codigos = [];
      this.ultimoPedido = { pedido, total, esperado };
    },

    /** Se supo en qué quedó un envío sin respuesta: entró, o alguien envió antes. */
    resolverEnvio(ultimo, mio) {
      if (mio) this.quedoEnCocina(ultimo);
      this.envio = null;
      this.falloEnvio = null;
    },

    fallar(motivo, detalle = "") {
      this.falloEnvio = { motivo, detalle };
      return { ok: false, motivo, detalle };
    },

    /**
     * Saca del carrito lo que ya está en cocina. Se resta en vez de vaciar:
     * si alcanzó a agregar algo después de mostrar el código, eso no se ha pedido.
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
